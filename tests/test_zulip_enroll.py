import configparser
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

CLIENT = Path(__file__).resolve().parents[1] / "scripts/zulip-enroll"


class SessionEnrollment(unittest.TestCase):
    def test_retry_after_lost_reply(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            ssh = home / "ssh"
            ssh.write_text(f"#!{sys.executable}\n" + """
import hashlib, json, os, sys
from pathlib import Path
assert "IdentityFile=~/.config/pony-zulip/enrollment-key" in sys.argv
assert "UserKnownHostsFile=~/.config/pony-zulip/known_hosts" in sys.argv
assert "StrictHostKeyChecking=yes" in sys.argv and "GlobalKnownHostsFile=/dev/null" in sys.argv
assert "-i" not in sys.argv and "IdentityAgent=none" in sys.argv
req = json.load(sys.stdin)
log = Path(os.environ["HOME"]) / "requests"
if not log.exists():
    log.write_text(req["capability"] + "\\n")
    sys.exit(1)
with log.open("a") as out:
    print(req["capability"], file=out)
digest = hashlib.sha256(req["capability"].encode()).hexdigest()[:40]
print(json.dumps({"site": "https://zulip.elephant-moth.ts.net",
                  "email": f"agent-{digest}-bot@zulip.elephant-moth.ts.net", "key": "A"*32}))
""")
            ssh.chmod(0o700)
            env = dict(os.environ, PATH=tmp + ":" + os.environ["PATH"], HOME=tmp,
                       CODEX_THREAD_ID="first", PYTHONDONTWRITEBYTECODE="1")
            def run():
                return subprocess.run([CLIENT, "Test"], env=env, capture_output=True, text=True)
            lost = run()
            self.assertNotEqual(lost.returncode, 0)
            self.assertEqual(lost.stdout, "")
            resumed = run()
            self.assertEqual(resumed.returncode, 0, resumed.stderr)
            path = Path(resumed.stdout.strip())
            self.assertEqual(path.name, "zuliprc")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
            capabilities = (home / "requests").read_text().splitlines()
            self.assertEqual(capabilities[0], capabilities[1])
            self.assertRegex(capabilities[0], r"^[a-f0-9]{64}$")
            config = configparser.ConfigParser()
            config.read(path)
            self.assertEqual(config["api"]["site"], "https://zulip.elephant-moth.ts.net")
            self.assertEqual(config["api"]["key"], "A" * 32)
            digest = hashlib.sha256(capabilities[0].encode()).hexdigest()[:40]
            self.assertEqual(config["api"]["email"], f"agent-{digest}-bot@zulip.elephant-moth.ts.net")
            env["CODEX_THREAD_ID"] = "another"
            another = run()
            self.assertEqual(another.returncode, 0, another.stderr)
            self.assertNotEqual(another.stdout, resumed.stdout)
            self.assertNotEqual((home / "requests").read_text().splitlines()[-1], capabilities[0])
