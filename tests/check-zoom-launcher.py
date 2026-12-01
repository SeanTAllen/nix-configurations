import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


LAUNCHER = Path(__file__).resolve().parents[1] / "modules" / "launch-zoom.sh"
WINDOWS = ["niri", "msg", "-j", "windows"]
WATCHER = "org.kde.StatusNotifierWatcher"
ITEM = "org.kde.StatusNotifierItem"


def get_property(service, path, interface, name):
    return ["busctl", "call", service, path, "org.freedesktop.DBus.Properties",
            "Get", "ss", interface, name]


GET_ITEMS = get_property(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisteredStatusNotifierItems")


def variant(signature, data):
    return {"type": "v", "data": [{"type": signature, "data": data}]}


def activate(service, path):
    return ["busctl", "call", service, path, ITEM, "Activate", "ii", "0", "0"]


def actions(calls):
    return [call for call in calls if call[0] == "zoom" or "Activate" in call]


class ZoomLauncher(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.calls = self.root / "calls"
        fake = f"#!{sys.executable}\n" + """
import json, os, sys, time
from pathlib import Path
name = Path(sys.argv[0]).name
args = sys.argv[1:]
if name == "busctl":
    if not {"--user", "--timeout=1s", "--auto-start=no"}.issubset(args):
        sys.exit(1)
    if "Get" in args and not {"-j", "--json=short", "--json=pretty"}.intersection(args):
        sys.exit(1)
    args = [arg for arg in args if not arg.startswith("-")]
command = [name, *args]
with open(os.environ["CALLS"], "a") as log:
    print(json.dumps(command), file=log)
if name == "zoom":
    sys.exit(37)
for expected, status, output in json.loads(os.environ["REPLIES"]):
    if expected == command:
        if name == "niri" and status is None:
            time.sleep(3)
        print(json.dumps(output))
        sys.exit(status)
sys.exit(1)
"""
        for tool in ["niri", "busctl", "zoom"]:
            path = self.root / tool
            path.write_text(fake)
            path.chmod(0o755)

    def launch(self, *args, windows=(), niri_status=0, items=(), identities=(),
               failed_activations=()):
        replies = [
            (WINDOWS, niri_status, windows),
            (GET_ITEMS, int(items is None), variant("as", items)),
        ]
        for service, path, identity in identities:
            replies.append((get_property(service, path, ITEM, "Id"), 0, variant("s", identity)))
            status = 9 if (service, path) in failed_activations else 0
            replies.append((activate(service, path), status, None))
        self.calls.write_text("")
        env = {**os.environ, "PATH": f"{self.root}:{os.environ['PATH']}",
               "CALLS": str(self.calls), "REPLIES": json.dumps(replies)}
        result = subprocess.run(["bash", "-euo", "pipefail", LAUNCHER, *args],
                                env=env, capture_output=True, timeout=5)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        return result.returncode, calls

    def test_arguments_go_directly_to_zoom(self):
        for args in [["zoommtg://example.test/join?id=123&pwd=%24"],
                     ["--url", "a b", ""], [""]]:
            with self.subTest(args=args):
                self.assertEqual(self.launch(*args), (37, [["zoom", *args]]))

    def test_visible_zoom_or_unavailable_niri_launches_zoom(self):
        for windows, status in [([{"app_id": "other"}, {"app_id": "zoom"}], 0),
                                ([], 1), (None, 0), ([], None)]:
            with self.subTest(windows=windows, status=status):
                self.assertEqual(self.launch(windows=windows, niri_status=status),
                                 (37, [WINDOWS, ["zoom"]]))

    def test_empty_or_unavailable_watcher_launches_zoom(self):
        for items in [[], None]:
            with self.subTest(items=items):
                self.assertEqual(self.launch(items=items), (37, [WINDOWS, GET_ITEMS, ["zoom"]]))

    def test_activate_only_the_matching_item(self):
        for service, path, entry in [
            (":1.42", "/tray/zoom", ":1.42/tray/zoom"),
            (":1.42", "/StatusNotifierItem", ":1.42"),
            ("us.zoom.Client", "/tray/zoom", "us.zoom.Client/tray/zoom"),
            ("us.zoom.Client", "/StatusNotifierItem", "us.zoom.Client"),
        ]:
            with self.subTest(entry=entry):
                items = [":1.1/Stale", ":1.2/Decoy", ":1.3/Invalid", entry]
                identities = [(":1.2", "/Decoy", "Zoom"), (":1.3", "/Invalid", None),
                              (service, path, "zoom")]
                status, calls = self.launch(windows=[{"app_id": "other", "title": "Zoom"}],
                                            items=items, identities=identities)
                self.assertEqual(status, 0)
                self.assertEqual(actions(calls), [activate(service, path)])

    def test_failed_activation_falls_back_to_zoom(self):
        status, calls = self.launch(items=[":1.42/Tray"],
                                    identities=[(":1.42", "/Tray", "zoom")],
                                    failed_activations=[(":1.42", "/Tray")])
        self.assertEqual(status, 37)
        self.assertEqual(actions(calls), [activate(":1.42", "/Tray"), ["zoom"]])

    def test_second_zoom_item_accepts_activation(self):
        status, calls = self.launch(items=[":1.42/Tray", ":1.65/Tray"],
                                    identities=[(":1.42", "/Tray", "zoom"), (":1.65", "/Tray", "zoom")],
                                    failed_activations=[(":1.42", "/Tray")])
        self.assertEqual(status, 0)
        self.assertEqual(actions(calls), [activate(":1.42", "/Tray"), activate(":1.65", "/Tray")])


if __name__ == "__main__":
    unittest.main()
