import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
EXPORTER = BASE / "export.py"
PROFILES = ("Default", "Profile 1", "Profile 2")
STORE_A, STORE_B, UNPINNED, NONSTORE = (char * 32 for char in "abcf")
REWARDS = "brave.rewards.show_brave_rewards_button_in_location_bar"
VPN = "brave.brave_vpn.show_button"
LEO = "brave.ai_chat.show_toolbar_button"
BACKGROUND = "background_mode.enabled"
SENTINEL = "synthetic-private-marker-9ab2e7e5"
ABSENT = object()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def value(tree, path):
    for part in path.split("."):
        if not isinstance(tree, dict) or part not in tree:
            return ABSENT
        tree = tree[part]
    return tree


def install_extensions(profile, installed):
    entries = {}
    for ext in installed:
        entries[ext] = {
            "location": 1,
            "state": 1,
            "path": "1.0_0",
            "from_webstore": ext != NONSTORE,
            "ignored": SENTINEL,
        }
        write(
            profile / "Extensions" / ext / "1.0_0" / "manifest.json",
            {"name": f"Extension {ext[0]}", "version": "1.0"},
        )
    write(profile / "Secure Preferences", {"extensions": {"settings": entries}})


class ExportTests(unittest.TestCase):
    def test_authorized_order_settings_and_secret_exclusions_under_encryption(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp = Path(tmp)
            source = temp / "windows"
            names = ("Personal fixture", "Pony fixture", "Work fixture")
            write(
                source / "Local State",
                {
                    "profile": {
                        "info_cache": {
                            p: {"name": name, "user_name": SENTINEL}
                            for p, name in zip(PROFILES, names)
                        }
                    },
                    "background_mode": {"enabled": False},
                    "secret": SENTINEL,
                },
            )
            pins = ([STORE_B, NONSTORE, STORE_A], [], [STORE_A])
            expected_pins = ([STORE_B, STORE_A], [], [STORE_A])
            for i, profile in enumerate(PROFILES):
                folder = source / profile
                install_extensions(folder, [STORE_A, STORE_B, UNPINNED, NONSTORE])
                write(
                    folder / "Preferences",
                    {
                        "brave": {
                            "rewards": {"show_brave_rewards_button_in_location_bar": i == 1},
                            "brave_vpn": {"show_button": i == 2},
                            "ai_chat": {"show_toolbar_button": i == 0},
                        },
                        "extensions": {"pinned_extensions": pins[i]},
                        "default_search_provider_data": {
                            "mirrored_template_url_data": {
                                "short_name": "Kagi",
                                "url": "https://kagi.com/search?token="
                                + SENTINEL
                                + "&q={searchTerms}",
                            }
                        },
                        "profile": {
                            "content_settings": {
                                "exceptions": {
                                    "trackers": {
                                        "https://" + SENTINEL + ".invalid,*": {"setting": 1}
                                    },
                                }
                            }
                        },
                    },
                )
                for excluded in ("Login Data", "History", "Web Data", "Cookies"):
                    (folder / excluded).write_text(SENTINEL)
                write(folder / "Local Extension Settings" / STORE_A / "data", {"private": SENTINEL})
            key = temp / "key"

            def run(args):
                return subprocess.run(args, capture_output=True, check=True)

            run(["age-keygen", "-o", str(key)])
            recipient = run(["age-keygen", "-y", str(key)]).stdout.decode().strip()
            encrypted = temp / "payload.age"
            proc = run([sys.executable, str(EXPORTER), str(source), str(encrypted), recipient])
            self.assertNotIn(SENTINEL.encode(), proc.stdout + proc.stderr)
            self.assertTrue(encrypted.read_bytes().startswith(b"age-encryption.org/v1\n"))
            decrypted = run(["age", "-d", "-i", str(key), str(encrypted)]).stdout
            self.assertNotIn(SENTINEL.encode(), decrypted)
            payload = json.loads(decrypted)
            self.assertIs(payload["global"][BACKGROUND], False)
            self.assertEqual([p["name"] for p in payload["profiles"]], list(names))
            for i, p in enumerate(payload["profiles"]):
                self.assertEqual(p["pins"], expected_pins[i])
                self.assertEqual({e["id"] for e in p["extensions"]}, {STORE_A, STORE_B, UNPINNED})
                self.assertEqual(
                    tuple(value(p["settings"], k) for k in (REWARDS, VPN, LEO)),
                    (i == 1, i == 2, i == 0),
                )
                self.assertIs(value(p["settings"], BACKGROUND), ABSENT)


class ProfileDirectoriesTests(unittest.TestCase):
    def test_custom_kagi_requires_a_public_search_template(self):
        from export import public_kagi

        for address in (None, 42, "https://[", "https://example.invalid/search?q={searchTerms}"):
            self.assertFalse(public_kagi({"short_name": "Kagi", "url": address}))
        self.assertTrue(
            public_kagi({"short_name": "Kagi", "url": "https://kagi.com/search?q={searchTerms}"})
        )

    def test_rejects_invalid_and_repeated_profile_paths(self):
        from install import records_by_directory
        from schema import profile_directories

        for names in (
            [],
            ["../Default"],
            ["/Default"],
            ["Profile 0"],
            ["Profile 03"],
            ["Default", "Default"],
            ["Default", "Profile 1/Preferences"],
        ):
            with self.subTest(names=names):
                with self.assertRaises(ValueError):
                    profile_directories(names)
                with self.assertRaises(ValueError):
                    records_by_directory(
                        {"version": 2, "profiles": [{"directory": n} for n in names]}
                    )

    def test_old_three_profile_archives_remain_readable(self):
        from install import records_by_directory

        self.assertEqual(
            list(records_by_directory({"version": 1, "profiles": [{}, {}, {}]})), list(PROFILES)
        )


if __name__ == "__main__":
    unittest.main()
