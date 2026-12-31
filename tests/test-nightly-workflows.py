import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import TestCase, main


SYSTEM = Path(sys.argv.pop(1))
UNITS = SYSTEM / "etc/systemd/system"
SCHEDULE = {
    "ponyc": "20:00",
    "changelog-bot-action": "20:15",
    "changelog-tool": "20:15",
    "cloudsmith-uploader": "20:15",
    "corral": "20:15",
    "github-labeler": "20:15",
    "ponyup": "20:15",
    "release-notes-bot-action": "20:15",
    "release-notes-reminder-bot-action": "20:15",
    "repository-dispatch": "20:15",
}


class NightlyWorkflowTests(TestCase):
    def test_enabled_schedules(self):
        enabled = UNITS / "timers.target.wants"
        self.assertEqual(
            {path.name for path in enabled.glob("nightly-*.timer")},
            {f"nightly-{repo}.timer" for repo in SCHEDULE},
        )
        for repo, time in SCHEDULE.items():
            with self.subTest(repo=repo):
                unit = (enabled / f"nightly-{repo}.timer").read_text().splitlines()
                self.assertIn("AccuracySec=1s", unit)
                self.assertFalse(any(line.startswith("Persistent=") and
                                     line.partition("=")[2].lower() in {"1", "true", "yes", "on"}
                                     for line in unit))
                self.assertEqual(
                    [line for line in unit if line.startswith("OnCalendar=")],
                    [f"OnCalendar=*-*-* {time}:00 America/New_York"],
                )

    def test_dispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            curl = work / "curl"
            curl.write_text('#!/bin/sh\nprintf "%s\\0" "$@" > "$ARGS"\nprintf "%s" "$STATUS"\nexit "$CODE"\n')
            curl.chmod(0o700)
            env = dict(os.environ, PATH=directory, CREDENTIALS_DIRECTORY=directory,
                       ARGS=str(work / "args"), STATUS="204", CODE="0")
            for repo in SCHEDULE:
                with self.subTest(repo=repo):
                    unit = (UNITS / f"nightly-{repo}.service").read_text().splitlines()
                    self.assertIn("LoadCredential=authorization:/run/secrets/nightly-authorization", unit)
                    command, = [line.removeprefix("ExecStart=").split() for line in unit if line.startswith("ExecStart=")]
                    subprocess.run(command, env=env, check=True, capture_output=True)
                    argv = (work / "args").read_bytes().decode().rstrip("\0").split("\0")
                    self.assertEqual(argv[argv.index("--write-out") + 1], "%{http_code}")
                    self.assertEqual(argv[-1], f"https://api.github.com/repos/ponylang/{repo}/actions/workflows/nightlies.yml/dispatches")
                    self.assertEqual(json.loads(argv[argv.index("--json") + 1]), {"ref": "main", "return_run_details": False})
                    self.assertEqual([argv[i + 1] for i, arg in enumerate(argv) if arg == "--header"], [
                        f"@{work}/authorization", "Accept: application/vnd.github+json",
                        "X-GitHub-Api-Version: 2022-11-28",
                    ])
            for status, code in [("403", "0"), ("204", "7")]:
                with self.subTest(status=status, code=code):
                    result = subprocess.run(command, env=dict(env, STATUS=status, CODE=code), capture_output=True)
                    self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    main()
