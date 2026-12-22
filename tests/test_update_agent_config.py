import fcntl
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


COMMAND = ["bash", Path(__file__).resolve().parents[1] / "home/update-agent-config.sh"]


class UpdateAgentConfigTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = root / "test home"
        self.runtime = root / "runtime"
        self.runtime.mkdir()
        self.env = {
            **os.environ, "HOME": str(self.home), "XDG_RUNTIME_DIR": str(self.runtime),
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test", "GIT_COMMITTER_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.org", "GIT_COMMITTER_EMAIL": "test@example.org",
        }
        self.skills = self.home / "code/ponylang/llm-skills"
        self.personal = self.home / "code/seantallen/agent-skills"
        self.legacy = self.personal.with_name("claude")
        self.origins = {}
        for repo in (self.skills, self.personal):
            origin = root / repo.name
            self.origins[repo] = origin
            origin.mkdir()
            self.git(origin, "init", "-b", "main")
            self.commit_installer(repo, "raise SystemExit(99)")
            repo.parent.mkdir(parents=True)
            self.git(repo.parent, "clone", str(origin), str(repo))
            self.commit_installer(repo, "from pathlib import Path\nimport sys\n"
                                  "print('install', Path.cwd().name, sys.argv[1:])")

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True,
                              capture_output=True, text=True, timeout=10).stdout.strip()

    def commit_installer(self, repo, code):
        origin = self.origins[repo]
        (origin / "install.py").write_text(code + "\n")
        self.git(origin, "add", "install.py")
        self.git(origin, "commit", "-m", "Update installer")

    def update(self, expected_status=0, *args, errors=()):
        result = subprocess.run([*COMMAND, *args], cwd=self.home, env=self.env, capture_output=True,
                                text=True, timeout=15)
        if expected_status is None:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertEqual(result.returncode, expected_status, result.stdout + result.stderr)
        for error in errors:
            self.assertIn(str(error), result.stderr)
        return [line for line in result.stdout.splitlines() if line.startswith("install ")]

    def test_updates_and_reinstalls_in_order(self):
        self.git(self.skills, "config", "branch.main.merge", "refs/heads/other")
        for _ in range(2):
            self.assertEqual(self.update(), ["install llm-skills []", "install agent-skills ['--profile', 'pony']"])

    def test_updates_legacy_checkout(self):
        self.personal.rename(self.legacy)
        self.assertEqual(self.update(), ["install llm-skills []", "install claude ['--profile', 'pony']"])

    def assert_conflict(self, *repos):
        before = [self.git(repo, "rev-parse", "HEAD") for repo in repos]
        self.assertEqual(self.update(1, errors=(self.personal, self.legacy)), [])
        self.assertEqual([self.git(repo, "rev-parse", "HEAD") for repo in repos], before)

    def test_rejects_both_paths_before_either_pull(self):
        self.git(self.home, "clone", str(self.personal), str(self.legacy))
        self.git(self.legacy, "remote", "set-url", "origin", str(self.origins[self.personal]))
        self.assert_conflict(self.skills, self.personal, self.legacy)

    def test_rejects_dangling_legacy_link(self):
        self.legacy.symlink_to("missing")
        self.assert_conflict(self.skills, self.personal)

    def test_rejects_dangling_agent_skills_link(self):
        self.personal.rename(self.legacy)
        self.personal.symlink_to("missing")
        self.assert_conflict(self.skills, self.legacy)

    def test_checks_second_checkout_before_first_pull(self):
        original = self.git(self.skills, "rev-parse", "HEAD")
        self.git(self.personal, "config", "status.showUntrackedFiles", "no")
        for state in ("untracked", "staged", "feature", "detached", "missing"):
            with self.subTest(state=state):
                if state == "untracked":
                    (self.personal / "work").touch()
                elif state == "staged":
                    self.git(self.personal, "add", "work")
                elif state == "feature":
                    self.git(self.personal, "switch", "-c", "work")
                elif state == "detached":
                    self.git(self.personal, "switch", "--detach")
                else:
                    self.personal.rename(self.personal.with_name("elsewhere"))
                self.assertEqual(self.update(1), [])
                self.assertEqual(self.git(self.skills, "rev-parse", "HEAD"), original)
                if state == "staged":
                    self.git(self.personal, "reset", "--hard")

    def test_checks_first_checkout_for_local_edits(self):
        original = self.git(self.skills, "rev-parse", "HEAD")
        (self.skills / "local-notes").touch()
        self.assertEqual(self.update(1), [])
        self.assertEqual(self.git(self.skills, "rev-parse", "HEAD"), original)

    def test_rejects_arguments(self):
        self.assertEqual(self.update(2, "antithesis"), [])

    def test_diverged_main_stops_without_merging(self):
        self.git(self.skills, "config", "pull.rebase", "false")
        self.git(self.skills, "commit", "--allow-empty", "-m", "Local work")
        original = self.git(self.skills, "rev-parse", "HEAD")
        self.update(None)
        self.assertEqual(self.git(self.skills, "rev-parse", "HEAD"), original)

    def test_first_install_failure_stops_before_second_pull(self):
        self.commit_installer(self.skills, "raise SystemExit(42)")
        original = self.git(self.personal, "rev-parse", "HEAD")
        self.assertEqual(self.update(42), [])
        self.assertEqual(self.git(self.personal, "rev-parse", "HEAD"), original)
        self.commit_installer(self.skills, "print('install recovered')")
        self.assertEqual(self.update(), ["install recovered", "install agent-skills ['--profile', 'pony']"])

    def test_concurrent_update_leaves_checkouts_untouched(self):
        original = self.git(self.skills, "rev-parse", "HEAD")
        with (self.runtime / "update-agent-config.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.update(1), [])
        self.assertEqual(self.git(self.skills, "rev-parse", "HEAD"), original)
