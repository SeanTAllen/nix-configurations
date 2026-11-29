from pathlib import Path
import re
import unittest

import yaml


class WarrenRecipients(unittest.TestCase):
    def test_warren_secrets_match_host_and_recovery_rule(self):
        repo = Path(__file__).resolve().parents[2]
        secret = Path("secrets/pony-warren/guest-lifecycle.yaml")
        rules = yaml.safe_load((repo / ".sops.yaml").read_text())["creation_rules"]
        selected = next(r for r in rules if re.search(r["path_regex"], str(secret)))
        expected = {
            "age1m202xxsjtepdfc597frvh9wtltra8ghftfw84hlw9ej5844kyq7sdr3ngq",
            "age1m8e4fgnj6gxzdnvw705cgx4cu062nxs0fywakpths4t0pyhekfjqx7e3pj",
        }
        self.assertEqual({s.strip() for s in selected["age"].split(",")}, expected)
        encrypted = yaml.safe_load((repo / secret).read_text())
        self.assertEqual({r["recipient"] for r in encrypted["sops"]["age"]}, expected)
        for name in ("client_id", "client_secret"):
            self.assertTrue(encrypted[name].startswith("ENC[AES256_GCM,"))
