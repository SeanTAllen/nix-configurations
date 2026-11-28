import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "home/brave-tab-shortcuts.py"
LEFT = "Meta+Control+ArrowLeft"
RIGHT = "Meta+Control+ArrowRight"
REORDERED_LEFT = "Control+Meta+ArrowLeft"


class BraveTabShortcuts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name)
        self.root = self.config / "BraveSoftware/Brave-Browser"
        self.first = self.root / "Default/Preferences"
        self.last = self.root / "Profile 4/Preferences"
        for path in (self.first, self.last):
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"brave": {"accelerators": {
                "34017": ["Control+PageUp"], "34016": ["Control+PageDown"],
            }}}))
        self.original = self.first.read_bytes()
        self.state = self.root / "Local State"
        self.state.write_text(json.dumps({"profile": {"info_cache": {
            "Default": {}, "Profile 4": {}, "Guest Profile": {}, "System Profile": {},
        }}}))

    def apply(self):
        return subprocess.run(
            [sys.executable, SCRIPT], text=True, capture_output=True,
            env={**os.environ, "XDG_CONFIG_HOME": str(self.config)},
        )

    def test_adds_both_directions_and_keeps_profile_customizations(self):
        guest = self.root / "Guest Profile/Preferences"
        guest.parent.mkdir()
        guest.write_text("{}")
        self.last.write_text(json.dumps({
            "unrelated": 17,
            "brave": {
                "accelerators": {"34017": [REORDERED_LEFT, "Alt+KeyB"], "34016": [], "1": ["Alt+KeyC"]},
                "default_accelerators": {"34016": ["Control+PageDown"]},
            },
        }))
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.first.read_bytes()), {"brave": {"accelerators": {
            "34017": ["Control+PageUp", LEFT], "34016": ["Control+PageDown", RIGHT],
        }}})
        self.assertEqual(json.loads(self.last.read_bytes()), {"unrelated": 17, "brave": {
            "accelerators": {"34017": [REORDERED_LEFT, "Alt+KeyB"], "34016": [RIGHT], "1": ["Alt+KeyC"]},
            "default_accelerators": {"34016": ["Control+PageDown"]},
        }})
        self.assertEqual(guest.read_text(), "{}")
        for path in (self.first, self.last):
            os.utime(path, (1, 1))
        before = [(p.read_bytes(), p.stat().st_ino) for p in (self.first, self.last)]
        self.assertEqual(self.apply().returncode, 0)
        self.assertEqual(before, [(p.read_bytes(), p.stat().st_ino) for p in (self.first, self.last)])
        self.assertEqual([p.stat().st_mtime_ns for p in (self.first, self.last)], [10**9, 10**9])

    def test_preserves_a_reassigned_stock_shortcut(self):
        self.first.write_text(json.dumps({
            "brave": {"accelerators": {"12": ["Control+PageDown"]},
                      "default_accelerators": {"34016": ["Control+PageDown"]}},
        }))
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        shortcuts = json.loads(self.first.read_bytes())["brave"]["accelerators"]
        self.assertEqual(shortcuts["34016"], [RIGHT])
        self.assertEqual(shortcuts["12"], ["Control+PageDown"])

    def test_running_browser(self):
        (self.root / "SingletonLock").symlink_to("dolly-12345")
        result = self.apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Quit Brave", result.stderr)
        self.assertEqual([p.read_bytes() for p in (self.first, self.last)], [self.original, self.original])

    def test_rejects_invalid_or_conflicting_later_profile_before_writing(self):
        for contents, message in [
            ("{", "Profile 4"),
            ('{"brave":{"accelerators":{"12":"Alt+KeyZ"}}}', "Invalid Brave accelerator"),
            (json.dumps({"brave": {"accelerators": {"12": [LEFT]}}}), "already belongs"),
            (json.dumps({"brave": {"accelerators": {"12": [REORDERED_LEFT]}}}), "already belongs"),
            ("{}", "Open this profile in Brave once"),
        ]:
            with self.subTest(contents=contents):
                self.last.write_text(contents)
                result = self.apply()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertEqual(self.first.read_bytes(), self.original)
                self.assertEqual(self.last.read_text(), contents)

    def apply_with_concurrent_change(self, change, message):
        install = runpy.run_path(str(SCRIPT))["install"]
        create_temp = tempfile.NamedTemporaryFile

        def change_before_write(*args, **kwargs):
            if kwargs["dir"] == self.first.parent:
                change()
            return create_temp(*args, **kwargs)

        with patch.object(tempfile, "NamedTemporaryFile", change_before_write):
            with self.assertRaisesRegex(ValueError, message):
                install(self.root)
        self.assertEqual(self.last.read_bytes(), self.original)

    def test_browser_starts_before_replacement(self):
        lock = self.root / "SingletonLock"
        self.apply_with_concurrent_change(lambda: lock.symlink_to("dolly-12345"), "Quit Brave")
        self.assertEqual(self.first.read_bytes(), self.original)

    def test_preferences_change_before_replacement(self):
        edited = b'{"new_browser_setting":true}'
        self.apply_with_concurrent_change(lambda: self.first.write_bytes(edited), "changed during setup")
        self.assertEqual(self.first.read_bytes(), edited)

    def test_rejects_linked_preferences(self):
        self.last.unlink()
        self.last.symlink_to(self.first)
        result = self.apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ordinary Preferences file", result.stderr)
        self.assertEqual(self.first.read_bytes(), self.original)
