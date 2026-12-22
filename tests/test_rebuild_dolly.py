import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


COMMAND = ["bash", Path(__file__).resolve().parents[1] / "home/rebuild-dolly.sh"]


class RebuildDollyTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = root / "test home"
        self.repo = self.home / "code/seantallen/nix-configurations"
        self.origin = root / "origin"
        self.origin.mkdir()
        self.log = root / "sudo.log"
        for tool in ("bash", "git"):
            (root / tool).symlink_to(shutil.which(tool))
        sudo = root / "sudo"
        sudo.write_text(
            '#!/bin/sh\nset -eu\n'
            'printf "%s\\n" "$PWD" "$(git rev-parse HEAD)" "$@" >> "$LOG"\n'
            'exit "${SUDO_STATUS:-0}"\n'
        )
        sudo.chmod(0o700)
        self.env = {
            "HOME": str(self.home), "PATH": str(root),
            "LOG": str(self.log), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test", "GIT_COMMITTER_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.org", "GIT_COMMITTER_EMAIL": "test@example.org",
        }
        self.git(self.origin, "init", "-b", "main")
        (self.origin / "flake.nix").write_text("original")
        (self.origin / "README.md").write_text("original")
        self.git(self.origin, "add", "flake.nix", "README.md")
        self.git(self.origin, "commit", "-m", "Initial")
        self.repo.parent.mkdir(parents=True)
        self.git(self.home, "clone", str(self.origin), str(self.repo))
        self.git(self.repo, "config", "pull.rebase", "true")

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True,
                              capture_output=True, text=True, timeout=10).stdout.strip()

    def rebuild(self, *args, **overrides):
        return subprocess.run([*COMMAND, *args], cwd=self.home, env=self.env | overrides,
                              capture_output=True, text=True, timeout=15)

    def advance(self):
        (self.origin / "flake.nix").write_text("updated")
        self.git(self.origin, "commit", "-am", "Update")

    def test_fast_forward_then_rebuild_even_when_current(self):
        self.advance()
        expected = [str(self.repo), self.git(self.origin, "rev-parse", "HEAD"),
                    "nixos-rebuild", "switch", "--flake", ".#dolly"]
        for count in (1, 2):
            result = self.rebuild()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.log.read_text().splitlines(), expected * count)

    def test_rebuild_failure_propagates(self):
        self.advance()
        self.assertEqual(self.rebuild(SUDO_STATUS="42").returncode, 42)
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"),
                         self.git(self.origin, "rev-parse", "HEAD"))

    def test_inherited_git_environment_cannot_redirect_the_update(self):
        other = self.home / "other"
        self.git(self.home, "clone", str(self.origin), str(other))
        before = self.git(other, "rev-parse", "HEAD")
        self.advance()
        (self.repo / "README.md").write_text("local edit")
        result = self.rebuild(GIT_DIR=str(other / ".git"), GIT_WORK_TREE=str(other))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.log.exists())
        for repo in (other, self.repo):
            self.assertEqual(self.git(repo, "rev-parse", "HEAD"), before)

    def post_merge(self, command):
        self.advance()
        hook = self.repo / ".git/hooks/post-merge"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\n" + command + "\n")
        hook.chmod(0o700)
        self.assertNotEqual(self.rebuild().returncode, 0)
        self.assertFalse(self.log.exists())

    def test_dirty_after_merge(self):
        self.post_merge(": > notes")
        self.assertTrue((self.repo / "notes").exists())

    def test_new_commit_after_merge(self):
        self.post_merge("git commit --allow-empty -m unexpected")
        self.assertEqual(self.git(self.repo, "log", "-1", "--format=%s"), "unexpected")
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")

    def test_unborn_branch_does_not_report_local_commits(self):
        self.repo.rename(self.repo.with_name("elsewhere"))
        self.git(self.home, "init", "-b", "main", str(self.repo))
        self.git(self.repo, "remote", "add", "origin", str(self.origin))
        result = self.rebuild()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("commits outside origin/main", result.stderr)
        self.assertFalse(self.log.exists())

    def assert_stops(self, *args):
        before = self.git(self.repo, "rev-parse", "HEAD")
        result = self.rebuild(*args)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.log.exists())
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), before)
        return result.stderr

    def test_extra_arguments(self):
        self.advance()
        self.assert_stops("boot")

    def test_missing_checkout(self):
        self.repo.rename(self.home / "elsewhere")
        self.git(self.home, "clone", str(self.origin), str(self.repo.parent))
        self.repo.mkdir()
        self.advance()
        self.assertIn("Missing Git checkout", self.assert_stops())

    def test_ignored_file_survives_incoming_collision(self):
        info = self.repo / ".git/info"
        info.mkdir(exist_ok=True)
        (info / "exclude").write_text("notes\n")
        local = self.repo / "notes"
        local.write_text("private")
        (self.origin / "notes").write_text("tracked")
        self.git(self.origin, "add", "notes")
        self.git(self.origin, "commit", "-m", "Track notes")
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")
        self.assert_stops()
        self.assertEqual(local.read_text(), "private")

    def test_wrong_branch_and_detached_head(self):
        self.advance()
        self.git(self.repo, "switch", "-c", "work")
        self.assert_stops()
        self.git(self.repo, "switch", "--detach")
        self.assert_stops()

    def test_dirty_checkout(self):
        self.advance()
        extra = self.repo / "notes"
        extra.write_text("local")
        self.assert_stops()
        self.git(self.repo, "add", "notes")
        self.assert_stops()
        self.git(self.repo, "reset", "--", "notes")
        extra.unlink()
        (self.repo / "README.md").write_text("local edit")
        self.assert_stops()

    def test_local_commits_ahead_and_diverged(self):
        self.git(self.repo, "commit", "--allow-empty", "-m", "Local")
        self.assertIn("commits outside origin/main", self.assert_stops())
        self.advance()
        self.assertIn("commits outside origin/main", self.assert_stops())

    def test_fetch_failure_with_stale_fetch_head(self):
        self.git(self.repo, "fetch", "origin", "main")
        self.origin.rename(self.origin.with_name("offline"))
        self.assert_stops()
