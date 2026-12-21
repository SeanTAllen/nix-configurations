import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest


HANDLER = pathlib.Path(__file__).resolve().parents[1] / "modules/open-container-url.py"


class BrowserHandoffTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = pathlib.Path(temp.name)
        self.profiles = self.config / "BraveSoftware/Brave-Browser"
        self.profiles.mkdir(parents=True)
        self.niri = self.config / "niri"
        self.niri.write_text('#!/bin/sh\nprintf "%s\\0" "$@" > "$XDG_CONFIG_HOME/arguments"\n')
        self.niri.chmod(0o755)

    def add_profiles(self, names):
        cache = {directory: {"name": name} for directory, name in names.items()}
        (self.profiles / "Local State").write_text(json.dumps({"profile": {"info_cache": cache}}))
        for directory in names:
            path = self.profiles / directory
            path.mkdir()
            (path / "Preferences").write_text("{}")

    def request(self, profile, line):
        (self.config / "arguments").unlink(missing_ok=True)
        result = subprocess.run(
            [sys.executable, HANDLER, profile, self.niri, "/brave"],
            input=line, capture_output=True, check=True,
            env=dict(os.environ, XDG_CONFIG_HOME=str(self.config)),
        )
        self.assertEqual(result.stderr, b"")
        return result.stdout

    def test_url_is_dispatched_verbatim_to_named_profile(self):
        self.add_profiles({"Default": "Personal", "Profile 19": "Antithesis", "Profile 8": "Pony"})
        url = b"https://example.invalid/a%20b?q=a&next=%24#part"
        for profile, directory in [("Pony", b"Profile 8"), ("Antithesis", b"Profile 19")]:
            with self.subTest(profile=profile):
                self.assertEqual(self.request(profile, url + b"\n"), b"OK\n")
                self.assertEqual(
                    (self.config / "arguments").read_bytes().split(b"\0"),
                    [b"msg", b"action", b"spawn", b"--", b"/brave",
                     b"--profile-directory=" + directory, b"--", url, b""],
                )

    def test_ambiguous_profile_is_rejected_even_if_one_copy_is_incomplete(self):
        self.add_profiles({"Profile 8": "Pony", "Profile 19": "Pony"})
        (self.profiles / "Profile 8/Preferences").unlink()
        self.assertEqual(self.request("Pony", b"https://example.invalid/\n"),
                         b"Cannot identify the Pony Brave profile on the host.\n")
        self.assertFalse((self.config / "arguments").exists())

    def test_missing_profile_is_rejected(self):
        self.add_profiles({"Default": "Personal"})
        self.assertEqual(self.request("Pony", b"https://example.invalid/\n"),
                         b"Cannot identify the Pony Brave profile on the host.\n")
        self.assertFalse((self.config / "arguments").exists())

    def test_malformed_requests_are_rejected_before_dispatch(self):
        self.add_profiles({"Default": "Pony"})
        for line in [b"file:///etc/hosts\n", b"http://foo|bar/\n", b"http://%xy/\n",
                     b"http://localhost:65536/\n", b"https://example.org/no-newline",
                     b"https://example.org/" + b"x" * 65536 + b"\n"]:
            with self.subTest(line=line[:40]):
                self.assertEqual(self.request("Pony", line), b"Expected a single HTTP or HTTPS URL.\n")
                self.assertFalse((self.config / "arguments").exists())
