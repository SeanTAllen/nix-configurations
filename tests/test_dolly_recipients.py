from pathlib import Path
import re
import unittest

import yaml


class DollyRecipients(unittest.TestCase):
    def test_zulip_recipients(self):
        repo = Path(__file__).resolve().parents[1]
        secret = Path("secrets/secrets.yaml")
        rules = yaml.safe_load((repo / ".sops.yaml").read_text())["creation_rules"]
        rule = next(r for r in rules if re.search(r["path_regex"], str(secret)))
        expected = {
            "age13a5uc9tz4hppx9ed9r9dn90m60nz3cgyxcsvtfck36ym7sqp5q4ql5n4dj",
            "age1m8e4fgnj6gxzdnvw705cgx4cu062nxs0fywakpths4t0pyhekfjqx7e3pj",
        }
        self.assertEqual({key.strip() for key in rule["age"].split(",")}, expected)
        encrypted = yaml.safe_load((repo / secret).read_text())
        self.assertEqual({r["recipient"] for r in encrypted["sops"]["age"]}, expected)
        for name in ("zuliprc", "zuliprc-seans-agent-bot"):
            self.assertTrue(encrypted[name].startswith("ENC[AES256_GCM,"))
