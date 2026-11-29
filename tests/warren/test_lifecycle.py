import base64
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hosts/pony-warren/guests"))
import lifecycle
import tailnet


class Inventory:
    def __init__(self):
        self.devices = {}
        self.keys = {}
        self.instances = {}
        self.key_requests = []
        self.deleted = []
        self.hidden = False
        self.failure = None
        self.fingerprint = base64.b64encode(bytes.fromhex("0000000b") + b"ssh-ed25519"
                                            + bytes.fromhex("00000020") + bytes(32)).decode()

    def interrupt(self, step):
        if self.failure == step:
            self.failure = None
            raise RuntimeError("interrupted " + step)

    def http(self, req, timeout):
        path = urlsplit(req.full_url).path.removeprefix("/api/v2/")
        method = req.get_method()
        response = None
        if path == "oauth/token":
            assert b"client_secret=fixture" in req.data
            response = {"access_token": "fixture-token"}
        elif req.headers["Authorization"] != "Bearer fixture-token":
            raise AssertionError("missing fixture access token")
        elif path == "tailnet/-/keys" and method == "POST":
            self.key_requests.append(json.loads(req.data))
            key_id = str(len(self.key_requests))
            self.keys[key_id] = "one-use-" + key_id
            response = {"id": key_id, "key": self.keys[key_id]}
        elif path.startswith("tailnet/-/keys/") and method == "DELETE":
            self.keys.pop(path.rsplit("/", 1)[1], None)
        elif path == "tailnet/-/devices" and method == "GET":
            response = {"devices": [] if self.hidden else list(self.devices.values())}
        elif path.startswith("device/"):
            device_id = path.split("/")[1]
            if self.failure == "403" or device_id not in self.devices:
                raise HTTPError(req.full_url, 403 if self.failure == "403" else 404, "", {}, None)
            if method == "GET":
                response = self.devices[device_id]
            elif method == "POST" and path.endswith("/name"):
                self.devices[device_id]["name"] = json.loads(req.data)["name"] + ".example.ts.net"
                self.interrupt("rename")
            elif method == "DELETE":
                del self.devices[device_id]
                self.deleted.append(device_id)
                self.interrupt("remove")
            else:
                raise AssertionError((method, path))
        else:
            raise AssertionError((method, path))
        return io.BytesIO(json.dumps(response).encode())

    def incus(self, command, *args, stdin=None, quiet=False):
        if command == "list":
            assert args[0] == "local:"
            return json.dumps([{k: guest[k] for k in ("name", "status", "config")}
                               for guest in self.instances.values()])
        if command == "init":
            image, name = (a.removeprefix("local:") for a in args[:2])
            assert name not in self.instances
            self.instances[name] = {
                "name": name, "image": image, "config": dict(a.split("=", 1) for a in args[3::2]),
                "status": "Stopped", "files": {},
            }
            self.interrupt("init")
            return ""
        name = args[-1 if command == "delete" else 0].removeprefix("local:")
        guest = self.instances[name]
        if command == "start":
            guest["status"] = "Running"
        elif command == "delete":
            del self.instances[name]
            self.interrupt("delete")
        elif command == "exec":
            cmd = args[args.index("--") + 1:]
            if cmd[0] == "sh" and "/etc/ssh/pony_authorized_keys" in cmd[2]:
                guest["files"]["authorized_keys"] = stdin
            elif cmd[0] == "sh" and stdin is None:
                return ""
            elif cmd[0] == "sh":
                assert stdin.decode() in self.keys.values()
                node = "node-" + cmd[-1]
                guest["node"] = node
                self.devices[node] = {"nodeId": node, "name": cmd[-1] + ".example.ts.net",
                                      "tags": ["tag:pony-warren-guest"], "addresses": ["100.64.0.1"]}
                self.interrupt("join")
            elif cmd == ("tailscale", "status", "--json"):
                return json.dumps({"Self": {"ID": guest["node"]}, "BackendState": "Running"})
            elif cmd == ("cat", "/etc/ssh/ssh_host_ed25519_key.pub"):
                return "ssh-ed25519 " + self.fingerprint
            else:
                raise AssertionError(cmd)
        else:
            raise AssertionError(command)
        return ""


class GuestLifecycle(unittest.TestCase):
    slot = "pony-warren-alpine-3-24"

    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("client_id", "client_secret"):
            (self.directory / name).write_text("fixture")
        keys = self.directory / "allowed"
        keys.write_text("fixture public key")
        self.inventory = Inventory()
        self.enterContext(patch.object(lifecycle, "STATE", self.directory))
        self.enterContext(patch.object(lifecycle, "KEYS", keys))
        api = tailnet.Tailnet(self.directory)
        self.enterContext(patch.object(lifecycle, "Tailnet", return_value=api))
        self.enterContext(patch.object(tailnet.request, "urlopen", self.inventory.http))
        self.enterContext(patch.object(lifecycle, "incus", self.inventory.incus))

    def execute(self, cmd):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            lifecycle.run(cmd)
        return output.getvalue()

    def state(self):
        return json.loads((self.directory / (self.slot + ".json")).read_text())

    def test_start_preserves_workspace(self):
        for slot, alias in [
            ("pony-warren-alpine-3-24", "pony-dev-alpine-3.24"),
            ("pony-warren-fedora-45", "pony-dev-fedora-45"),
            ("pony-warren-ubuntu-26", "pony-dev-ubuntu-26.04"),
        ]:
            cmd = "create-env " + slot
            initial = self.execute(cmd)
            guest = self.inventory.instances[slot]
            self.assertEqual(guest["image"], alias)
            self.assertEqual(guest["config"]["security.privileged"], "false")
            self.assertEqual(guest["files"]["authorized_keys"], b"fixture public key")
            guest["files"]["sentinel"] = "uncommitted"
            guest["status"] = "Stopped"
            node = guest["node"]
            self.assertEqual(self.execute(cmd), initial)
            self.assertEqual(guest["status"], "Running")
            self.assertEqual(guest["files"]["sentinel"], "uncommitted")
            self.assertIn(node, self.inventory.devices)
            self.assertIn("address 100.64.0.1\n", initial)
            self.assertIn(f"known_hosts {slot} ssh-ed25519 {self.inventory.fingerprint}\n", initial)
        self.assertEqual(len(self.inventory.key_requests), 3)
        for req in self.inventory.key_requests:
            self.assertEqual(req["capabilities"]["devices"]["create"], {
                "reusable": False, "ephemeral": False, "preauthorized": True,
                "tags": ["tag:pony-warren-guest"],
            })
        self.assertFalse(self.inventory.keys)

    def test_resume_refreshes_operator_keys(self):
        cmd = "create-env " + self.slot
        created = self.execute(cmd)
        (self.directory / "allowed").write_text("replacement key")
        self.assertEqual(self.execute(cmd), created)
        guest = self.inventory.instances[self.slot]
        self.assertEqual(guest["files"]["authorized_keys"], b"replacement key")

    def test_interrupted_creation(self):
        for step in ("init", "join", "rename"):
            self.inventory.failure = step
            with self.assertRaisesRegex(RuntimeError, "interrupted " + step):
                self.execute("create-env " + self.slot)
            generation = self.state()["generation"]
            self.assertIn(generation, self.execute("create-env " + self.slot))
            self.assertEqual(len(self.inventory.devices), 1)
            self.execute(f"dispose-env {self.slot} {generation}")
            self.assertFalse(self.inventory.devices)

    def test_replay_never_removes_replacement(self):
        self.execute("create-env " + self.slot)
        generation = self.state()["generation"]
        dispose = f"dispose-env {self.slot} {generation}"
        old = self.state()["device"]
        self.inventory.devices["decoy"] = dict(self.inventory.devices[old], nodeId="decoy")
        del self.inventory.instances[self.slot]
        self.inventory.failure = "remove"
        with self.assertRaisesRegex(RuntimeError, "interrupted remove"):
            self.execute(dispose)
        self.assertEqual(self.state()["phase"], "disposing")
        with self.assertRaisesRegex(RuntimeError, "Finish dispose"):
            self.execute("create-env " + self.slot)
        self.execute(dispose)
        self.execute(dispose)
        self.execute("create-env " + self.slot)
        replacement = self.state()["device"]
        with self.assertRaisesRegex(RuntimeError, "Generation"):
            self.execute(dispose)
        self.assertIn(replacement, self.inventory.devices)
        self.assertIn("decoy", self.inventory.devices)
        self.assertEqual(self.inventory.deleted, [old])

    def test_discovery_lag_during_disposal(self):
        self.inventory.failure = "join"
        with self.assertRaisesRegex(RuntimeError, "interrupted join"):
            self.execute("create-env " + self.slot)
        dispose = f"dispose-env {self.slot} {self.state()['generation']}"
        self.inventory.hidden = True
        retired = next(iter(self.inventory.devices))
        self.assertIn("Registration cleanup pending", self.execute(dispose))
        self.assertEqual(self.state()["phase"], "disposed")
        lifecycle.reconcile()
        self.assertIn(retired, self.inventory.devices)
        self.inventory.hidden = False
        self.execute("create-env " + self.slot)
        replacement = self.state()["device"]
        self.inventory.failure = "remove"
        with self.assertRaisesRegex(RuntimeError, "interrupted remove"):
            lifecycle.reconcile()
        lifecycle.reconcile()
        self.assertEqual(set(self.inventory.devices), {replacement})
        self.assertFalse(list(self.directory.glob("*.pending")))
        self.assertFalse(self.inventory.keys)

    def test_failed_identity_save_preserves_guest_for_retry(self):
        self.inventory.failure = "join"
        with self.assertRaisesRegex(RuntimeError, "interrupted join"):
            self.execute("create-env " + self.slot)
        dispose = f"dispose-env {self.slot} {self.state()['generation']}"
        save = lifecycle.Slot.save

        def reject_identity(slot, **changes):
            if "expected_node" in changes:
                raise OSError("no space for recovered identity")
            save(slot, **changes)

        with patch.object(lifecycle.Slot, "save", reject_identity):
            with self.assertRaisesRegex(OSError, "no space"):
                self.execute(dispose)
        self.assertIn(self.slot, self.inventory.instances)
        self.execute(dispose)
        lifecycle.reconcile()
        self.assertFalse(self.inventory.devices)

    def test_retry_after_queue_is_durable(self):
        self.inventory.failure = "join"
        with self.assertRaisesRegex(RuntimeError, "interrupted join"):
            self.execute("create-env " + self.slot)
        dispose = f"dispose-env {self.slot} {self.state()['generation']}"
        self.inventory.hidden = True
        save = lifecycle.Slot.save
        def crash_before_tombstone(slot, **changes):
            if changes.get("phase") == "disposed":
                raise RuntimeError("after queue write")
            save(slot, **changes)
        with patch.object(lifecycle.Slot, "save", crash_before_tombstone):
            with self.assertRaisesRegex(RuntimeError, "after queue write"):
                self.execute(dispose)
        self.inventory.hidden = False
        self.execute(dispose)
        lifecycle.reconcile()
        self.assertFalse(list(self.directory.glob("*.pending")))
        self.assertFalse(self.inventory.devices)

    def test_refuses_foreign_instance_and_retagged_device(self):
        self.execute("create-env " + self.slot)
        generation = self.state()["generation"]
        dispose = f"dispose-env {self.slot} {generation}"
        guest = self.inventory.instances[self.slot]
        guest["config"][lifecycle.GENERATION] = "foreign"
        with self.assertRaisesRegex(RuntimeError, "different generation"):
            self.execute(dispose)
        self.assertIn(self.slot, self.inventory.instances)
        guest["config"][lifecycle.GENERATION] = generation
        self.inventory.devices[guest["node"]]["tags"].append("tag:foreign")
        with self.assertRaisesRegex(RuntimeError, "ownership tag"):
            self.execute(dispose)
        self.assertFalse(self.inventory.deleted)
        self.assertEqual(self.state()["phase"], "disposing")
        self.inventory.failure = "403"
        with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            self.execute(dispose)
        self.assertFalse(self.inventory.deleted)

    def test_untrusted_host_key_and_device_id(self):
        cmd = "create-env " + self.slot
        self.execute(cmd)
        guest = self.inventory.instances[self.slot]
        guest["node"] = "different-id"
        with self.assertRaisesRegex(RuntimeError, "different tailnet identity"):
            self.execute(cmd)
        guest["node"] = self.state()["device"]
        valid = self.inventory.fingerprint
        for raw in (b"", b"wrong-algorithm".ljust(51, b"x"), bytes.fromhex("0000000b") + b"ssh-ed25519"):
            self.inventory.fingerprint = base64.b64encode(raw).decode()
            with self.assertRaisesRegex(RuntimeError, "Invalid"):
                self.execute(cmd)
        self.inventory.fingerprint = valid
        self.assertIn("known_hosts " + self.slot, self.execute(cmd))

    def test_enrollment_marker_is_unambiguous(self):
        marker = "pw-1234"
        owned = {"name": marker + ".test", "nodeId": "a", "tags": ["tag:pony-warren-guest"]}
        extra = dict(owned, nodeId="b", tags=["tag:pony-warren-guest", "tag:other"])
        other = dict(owned, nodeId="c", name=marker + "-2.test")
        api = tailnet.Tailnet(self.directory)
        for inventory in ([extra, other, owned], [owned, other, extra]):
            self.inventory.devices = {d["nodeId"]: d for d in inventory}
            self.assertEqual(api.discover(marker)["nodeId"], "a")
        self.inventory.devices["x"] = dict(owned, nodeId="x")
        with self.assertRaisesRegex(RuntimeError, "More than one"):
            api.discover(marker)
        self.assertEqual(self.inventory.deleted, [])

    def test_legacy_disposal_is_left_for_admin(self):
        self.execute("create-env " + self.slot)
        record = self.state()
        record.pop("verified")
        record["phase"] = "disposing"
        (self.directory / (self.slot + ".json")).write_text(json.dumps(record))
        self.assertIn("cleanup pending", self.execute(f"dispose-env {self.slot} {record['generation']}"))
        with contextlib.redirect_stdout(io.StringIO()) as output:
            lifecycle.reconcile()
        self.assertIn("Admin review required", output.getvalue())
        self.assertIn(record["device"], self.inventory.devices)
        self.assertFalse(self.inventory.deleted)

    def test_name_only_match_is_left_for_admin(self):
        self.inventory.failure = "join"
        with self.assertRaisesRegex(RuntimeError, "interrupted join"):
            self.execute("create-env " + self.slot)
        known = set(self.inventory.devices)
        del self.inventory.instances[self.slot]
        self.execute(f"dispose-env {self.slot} {self.state()['generation']}")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            lifecycle.reconcile()
            lifecycle.reconcile()
        self.assertEqual(output.getvalue().count("Admin review required"), 1)
        self.assertEqual(set(self.inventory.devices), known)
        pending, = self.directory.glob("*.pending")
        record = json.loads(pending.read_text())
        self.assertIn(record["review"], known)
        self.assertNotIn("device", record)

    def test_missing_guest_needs_disposal_before_replacement(self):
        self.execute("create-env " + self.slot)
        prior = self.state()
        del self.inventory.instances[self.slot]
        with self.assertRaisesRegex(RuntimeError, "Existing guest disappeared"):
            self.execute("create-env " + self.slot)
        self.assertEqual(self.state(), prior)
        self.assertNotIn(self.slot, self.inventory.instances)

    def test_api_must_confirm_pinned_id(self):
        self.execute("create-env " + self.slot)
        self.inventory.devices[self.state()["device"]]["nodeId"] = "not-owned"
        with self.assertRaisesRegex(RuntimeError, "saved device ID"):
            self.execute(f"dispose-env {self.slot} {self.state()['generation']}")
        self.assertFalse(self.inventory.deleted)

    def test_guest_must_confirm_enrollment(self):
        self.inventory.failure = "join"
        with self.assertRaisesRegex(RuntimeError, "interrupted join"):
            self.execute("create-env " + self.slot)
        self.inventory.instances[self.slot]["node"] = "wrong-id"
        with self.assertRaisesRegex(RuntimeError, "different device IDs"):
            self.execute("create-env " + self.slot)
        self.assertNotIn("device", self.state())
        self.assertTrue(next(iter(self.inventory.devices.values()))["name"].startswith("pw-"))

    def test_initialization_shares_the_image_cleanup_lock(self):
        import fcntl
        initialize = self.inventory.incus

        def probe(*args, **kwargs):
            if args[0] == "init":
                with (self.directory / "images.lock").open("a") as other:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(other, fcntl.LOCK_SH | fcntl.LOCK_NB)
            return initialize(*args, **kwargs)

        with patch.object(lifecycle, "incus", probe):
            self.execute("create-env " + self.slot)

    def test_controller_holds_only_this_slot_lock(self):
        other = self.directory / "pony-warren-fedora-45.lock"
        def probe(*args):
            import fcntl
            with (self.directory / (self.slot + ".lock")).open("a") as locked:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(locked, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with other.open("a") as available:
                fcntl.flock(available, fcntl.LOCK_EX | fcntl.LOCK_NB)
            raise RuntimeError("probe finished")
        with patch.object(lifecycle, "incus", probe), self.assertRaisesRegex(RuntimeError, "probe finished"):
            self.execute("create-env " + self.slot)
