import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import timedelta


TEMPLATE = Path(__file__).resolve().parents[1] / "modules" / "herdr-paplay.sh"


class HerdrSounds(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.bash = shutil.which("bash")
        self.herdr = self.root / "bin/.herdr-app-wrapped"
        self.herdr.parent.mkdir()
        shutil.copy2(self.bash, self.herdr)

        self.private = self.root / "libexec/herdr-sound"
        self.private.mkdir(parents=True)
        self.shim = self.private / "paplay"
        self.shim.write_text(TEMPLATE.read_text().replace("/usr/bin/env bash", self.bash)
                             .replace("@out@", str(self.root)))
        self.shim.chmod(0o755)

        self.players = self.root / "real players"
        self.players.mkdir()
        player = self.players / "paplay"
        player.write_text('#!/bin/sh\nprintf "%s\\0" "$@"\nexit 37\n')
        player.chmod(0o755)

    def play(self, parent, hour, minute, path):
        local_seconds = hour * 3600 + minute * 60 + 15
        seconds_west_of_utc = (int(time.time()) - local_seconds) % 86400
        env = {**os.environ, "PATH": path, "TZ": f"TST{timedelta(seconds=seconds_west_of_utc)}"}
        return subprocess.run([parent, "-c", '"$@"; exit $?', "caller", self.shim,
                               "a sound.mp3", ""], env=env, cwd=self.players, capture_output=True, timeout=5)

    def test_herdr_quiet_hours(self):
        path = f"{self.private}:{self.private}/:{self.players}"
        for hour, minute, quiet in [(21, 59, False), (22, 0, True), (0, 0, True),
                                    (7, 59, True), (8, 0, False), (9, 0, False)]:
            with self.subTest(hour=hour, minute=minute):
                result = self.play(self.herdr, hour, minute, path)
                self.assertEqual(result.returncode, 0 if quiet else 37, result.stderr)
                self.assertEqual(result.stdout, b"" if quiet else b"a sound.mp3\0\0")

    def test_other_callers_can_play_at_night(self):
        result = self.play(self.bash, 22, 0, f"{self.private}:{self.players}")
        self.assertEqual(result.returncode, 37, result.stderr)
        self.assertEqual(result.stdout, b"a sound.mp3\0\0")

    def test_empty_path_entry_searches_current_directory(self):
        result = self.play(self.bash, 22, 0, f"{self.private}:")
        self.assertEqual(result.returncode, 37, result.stderr)
        self.assertEqual(result.stdout, b"a sound.mp3\0\0")

    def test_missing_player_returns_127(self):
        result = self.play(self.herdr, 8, 0, str(self.private))
        self.assertEqual(result.returncode, 127, result.stderr)
