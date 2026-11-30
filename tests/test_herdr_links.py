import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest


TEMPLATE = Path(__file__).resolve().parents[1] / "modules" / "herdr-xdg-open.sh"


class HerdrLinks(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir="/tmp")))
        self.calls = root / "calls"
        self.opener = str(root / "real xdg-open")
        fake = f"#!{sys.executable}\n" + """
import json, os, sys
from pathlib import Path
name = Path(sys.argv[0]).name
with open(os.environ["CALLS"], "a") as calls:
    print(json.dumps([name, *sys.argv[1:]]), file=calls)
if name == "niri":
    sys.exit(int(os.environ["PROBE"] if sys.argv[1:] == ["msg", "version"] else os.environ["SPAWN"]))
sys.exit(37)
"""
        for path in [Path(self.opener), root / "niri"]:
            path.write_text(fake)
            path.chmod(0o755)
        self.script = root / "xdg-open"
        self.script.write_text(TEMPLATE.read_text().replace("@xdgOpen@", self.opener)
                               .replace("@niri@", str(root / "niri")))
        self.socket = str(root / "socket")
        self.enterContext(socket.socket(socket.AF_UNIX)).bind(self.socket)

    def route(self, *args, session=True, probe=0, spawn=0):
        self.calls.write_text("")
        env = {**os.environ, "CALLS": str(self.calls), "PROBE": str(probe), "SPAWN": str(spawn)}
        env.pop("NIRI_SOCKET", None)
        if session is not None:
            env["NIRI_SOCKET"] = self.socket if session is True else session
        result = subprocess.run(["bash", self.script, *args], env=env, timeout=5)
        return result.returncode, [json.loads(line) for line in self.calls.read_text().splitlines()]

    def test_web_links_spawn_once_even_on_dispatch_error(self):
        for url in ["http://example.test", "HtTpS://example.test/a%20b?x=1&y=$x#f"]:
            for status in [0, 42]:
                with self.subTest(url=url, status=status):
                    self.assertEqual(self.route(url, spawn=status), (status, [
                        ["niri", "msg", "version"],
                        ["niri", "msg", "action", "spawn", "--", self.opener, url],
                    ]))

    def test_other_arguments_go_directly_to_the_opener(self):
        for args in [[], [""], ["a file.txt"], ["mailto:user@example.test"], ["--help"],
                     ["xhttps://example.test"], ["http-report.txt"], ["https:/example.test"],
                     ["https://example.test", ""]]:
            with self.subTest(args=args):
                self.assertEqual(self.route(*args), (37, [["real xdg-open", *args]]))

    def test_web_link_without_a_working_session(self):
        url = "https://example.test"
        direct = ["real xdg-open", url]
        for session in [None, self.socket + ".missing", str(self.script)]:
            with self.subTest(session=session):
                self.assertEqual(self.route(url, session=session), (37, [direct]))
        self.assertEqual(self.route(url, probe=1), (37, [["niri", "msg", "version"], direct]))
