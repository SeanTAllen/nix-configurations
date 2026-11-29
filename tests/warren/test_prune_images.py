import fcntl
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hosts/pony-warren/guests"))
import prune_images


class ImageCleanup(unittest.TestCase):
    retired = "a" * 64
    rollback = "b" * 64

    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.now = 1000000
        self.enterContext(patch.object(prune_images.time, "time", side_effect=lambda: self.now))
        self.query = self.enterContext(patch.object(prune_images, "query", side_effect=self.inventory))
        self.delete = self.enterContext(patch.object(prune_images.subprocess, "run", side_effect=self.remove))
        self.aliases = []
        self.images = {self.retired, self.rollback}
        self.refs = {}
        self.on_instances = lambda: None

    def assert_exclusive(self):
        with (self.directory / "images.lock").open("a") as other:
            with self.assertRaises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_SH | fcntl.LOCK_NB)

    def inventory(self, path):
        self.assert_exclusive()
        if path == "/1.0/images?project=default&recursion=1":
            return [{"fingerprint": fp, "properties": {"pony.build-id": "builder"},
                     "aliases": self.aliases if fp == self.rollback else []}
                    for fp in self.images]
        if path == "/1.0/instances?all-projects=true":
            self.on_instances()
            return list(self.refs)
        for url, detail in self.refs.items():
            if path == url + "&recursion=1":
                return detail
        self.fail(f"Unexpected inventory request {path}")

    def remove(self, args, **kwargs):
        self.assert_exclusive()
        self.assertTrue(kwargs["check"])
        self.assertEqual(args[:-1], ["incus", "query", "-X", "DELETE", "--wait"])
        self.assertIn(args[-1], [f"local:/1.0/images/{fp}?project=default" for fp in self.images])
        self.images.remove(urlsplit(args[-1]).path.rsplit("/", 1)[1])

    def run_cleanup(self):
        prune_images.prune(self.directory)

    def deletions(self):
        return [urlsplit(call.args[0][-1]).path.rsplit("/", 1)[1] for call in self.delete.call_args_list]

    def test_seven_days_after_first_observation(self):
        self.aliases = ["pin"]
        self.run_cleanup()
        self.now += 604799
        self.run_cleanup()
        self.assertEqual(self.deletions(), [])
        self.now += 1
        self.run_cleanup()
        self.assertEqual(self.deletions(), [self.retired])

    def test_final_reference_restarts_grace(self):
        self.run_cleanup()
        self.now += 604800
        url = "/1.0/instances/sleeper?project=other"
        reads = iter([[], [{"config": {"volatile.base_image": self.rollback}}]])
        self.on_instances = lambda: self.refs.update({
            url: {"status": "Stopped", "config": {}, "snapshots": next(reads)}
        })
        self.run_cleanup()
        self.assertEqual(self.deletions(), [self.retired])
        self.assertNotIn(self.rollback, json.loads((self.directory / "unused-images.json").read_text()))
        self.on_instances = lambda: None
        self.refs.clear()
        self.run_cleanup()
        self.now += 604799
        self.run_cleanup()
        self.assertNotIn(self.rollback, self.deletions())
        self.now += 1
        self.run_cleanup()
        self.assertIn(self.rollback, self.deletions())

    def test_unreadable_aliases_in_either_scan_restart_grace(self):
        for final in (False, True):
            self.run_cleanup()
            self.now += 604800
            def malformed(path):
                rows = self.inventory(path)
                if path.startswith("/1.0/images") and (not final or self.refs):
                    rows[-1]["aliases"] = None
                return rows

            self.on_instances = lambda: self.refs.update({
                "/1.0/instances/ok?project=other": {"status": "Stopped", "config": {}, "snapshots": []}
            })
            with patch.object(prune_images, "query", side_effect=malformed):
                with self.assertRaisesRegex(ValueError, "image metadata"):
                    self.run_cleanup()
            self.assertEqual(self.deletions(), [])
            self.assertEqual(json.loads((self.directory / "unused-images.json").read_text()), {})
            self.refs.clear()
            self.on_instances = lambda: None

    def test_delete_failure_retries_only_remaining_candidate(self):
        self.run_cleanup()
        self.now += 604800
        def fail_second(args, **kwargs):
            if self.rollback in args[-1]:
                raise OSError("delete failed")
            self.remove(args, **kwargs)

        self.delete.side_effect = fail_second
        with self.assertRaisesRegex(OSError, "delete failed"):
            self.run_cleanup()
        state = json.loads((self.directory / "unused-images.json").read_text())
        self.assertEqual(set(state), {self.rollback})
        self.delete.side_effect = self.remove
        self.run_cleanup()
        self.assertEqual(self.deletions(), [self.retired, self.rollback, self.rollback])

    def test_incomplete_inventory_aborts_before_deleting(self):
        self.run_cleanup()
        url = "/1.0/instances/broken?project=other"
        for final in (False, True):
            for bad in ({"status": "Error", "config": {}, "snapshots": []}, {"status": "Stopped", "config": {}}, OSError("missing inventory")):
                with self.subTest(final=final, bad=bad):
                    self.on_instances = lambda: None
                    self.refs.clear()
                    self.run_cleanup()
                    self.now += 604800
                    reads = iter([None, bad] if final else [bad])
                    def incomplete():
                        item = next(reads)
                        if isinstance(item, Exception):
                            raise item
                        if item:
                            self.refs[url] = item
                    self.on_instances = incomplete
                    with self.assertRaises((OSError, ValueError, KeyError)):
                        self.run_cleanup()
                    self.assertEqual(self.deletions(), [])
                    self.assertEqual(json.loads((self.directory / "unused-images.json").read_text()), {})
                    self.on_instances = lambda: None
                    self.refs.clear()
                    self.run_cleanup()
                    self.assertEqual(self.deletions(), [])
