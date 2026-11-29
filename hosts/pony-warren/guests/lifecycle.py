import base64
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

from tailnet import Tailnet


IMAGES = {
    "pony-warren-ubuntu-26": "pony-dev-ubuntu-26.04",
    "pony-warren-alpine-3-24": "pony-dev-alpine-3.24",
    "pony-warren-fedora-45": "pony-dev-fedora-45",
}
STATE = Path("/var/lib/pony-warren")
KEYS = Path("/etc/pony-warren/guest.keys")
GENERATION = "user.pony-warren.generation"


def incus(*args, stdin=None, quiet=False):
    result = subprocess.run(
        ["incus", "--project", "default", *args], input=stdin or b"", stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL if quiet else None, timeout=180, check=False,
    )
    if result.returncode:
        raise RuntimeError(f"Incus {args[0]} failed (exit {result.returncode})")
    return result.stdout.decode()


def write_record(path, record):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as out:
        json.dump(record, out)
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Slot:
    def __init__(self, name, directory, api):
        self.name = name
        self.path = directory / (name + ".json")
        self.api = api
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {}

    def save(self, **changes):
        self.state.update(changes)
        write_record(self.path, self.state)

    def instance(self):
        records = json.loads(incus("list", "local:", "^" + self.name + "$", "--format=json"))
        return next((r for r in records if r["name"] == self.name), None)

    def check_owner(self, instance):
        if instance and instance["config"].get(GENERATION) != self.state.get("generation", ""):
            raise RuntimeError("The Incus instance belongs to a different generation")

    def guest(self, *args, stdin=None, quiet=False):
        return incus("exec", "local:" + self.name, "--mode=non-interactive", "--", *args,
                     stdin=stdin, quiet=quiet)

    def pin(self, device):
        self.save(device=device["nodeId"], verified=True)

    def revoke_key(self):
        if key := self.state.get("key"):
            self.api.revoke_key(key)
            self.save(key=None)

    def enroll(self):
        marker = "pw-" + self.state["generation"]
        device = self.api.discover(marker)
        if device is None:
            self.revoke_key()
            key = self.api.join_key()
            self.save(key=key["id"], join_attempted=True)
            self.guest("sh", "-ec", """
                umask 077
                f=$(mktemp /run/pony-join.XXXXXX)
                trap 'rm -f "$f"' EXIT
                cat >"$f"
                tailscale up --timeout=45s --hostname="$1" --auth-key="file:$f"
            """, "join", marker, stdin=key["key"].encode(), quiet=True)
            for _ in range(15):
                device = self.api.discover(marker)
                if device:
                    break
                time.sleep(1)
            if not device:
                raise RuntimeError("Waiting for the tagged enrollment device. Retry create-env.")
        status = json.loads(self.guest("tailscale", "status", "--json"))
        if status["Self"]["ID"] != device["nodeId"]:
            raise RuntimeError("The guest and the enrollment record report different device IDs")
        self.pin(device)
        self.revoke_key()

    def create(self):
        instance = self.instance()
        if self.state.get("phase") == "disposing":
            print(f"generation {self.state['generation']}", flush=True)
            raise RuntimeError("Finish dispose-env for this generation first")
        if self.state.get("phase") in (None, "disposed"):
            if instance:
                raise RuntimeError("An unmanaged instance already uses this name")
            self.state = {}
            self.save(phase="creating", generation=uuid.uuid4().hex)
        self.check_owner(instance)
        generation = self.state["generation"]
        print(f"generation {generation}", flush=True)
        if instance is None:
            if self.state.get("initialized"):
                raise RuntimeError("Existing guest disappeared. Dispose its generation first.")
            with (self.path.parent / "images.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_SH)
                incus("init", "local:" + IMAGES[self.name], "local:" + self.name,
                      "-c", GENERATION + "=" + generation, "-c", "security.privileged=false")
        if not self.state.get("initialized"):
            self.save(initialized=True)
        if not instance or instance["status"] == "Stopped":
            incus("start", "local:" + self.name)
        self.guest("sh", "-ec", """
            for i in $(seq 1 60); do
                if test -s /etc/ssh/ssh_host_ed25519_key.pub && tailscale status --json >/dev/null 2>&1; then
                    exit 0
                fi
                sleep 1
            done
            echo "Timed out waiting for the guest SSH key and Tailscale daemon" >&2
            exit 1
        """)
        installer = Path(__file__).with_name("install-keys.sh")
        self.guest("sh", "-ec", installer.read_text(), stdin=KEYS.read_bytes())
        if not self.state.get("device"):
            self.enroll()
        self.revoke_key()
        device_id = self.state["device"]
        device = self.api.device(device_id)
        if not device:
            raise RuntimeError("Saved tailnet device is missing. Dispose its generation first.")
        if device["name"].split(".")[0] != self.name:
            self.api.rename(device_id, self.name)
            device = self.api.device(device_id)
        if not device or device["name"].split(".")[0] != self.name:
            raise RuntimeError("Tailnet name could not be assigned")
        for _ in range(30):
            status = json.loads(self.guest("tailscale", "status", "--json"))
            if status["BackendState"] == "Running":
                if status["Self"]["ID"] != device_id:
                    raise RuntimeError("The running guest has a different tailnet identity")
                break
            time.sleep(1)
        else:
            raise RuntimeError("Waiting for the guest's saved tailnet identity. Retry create-env.")
        pub = self.guest("cat", "/etc/ssh/ssh_host_ed25519_key.pub").split()
        if len(pub) < 2 or pub[0] != "ssh-ed25519":
            raise RuntimeError("Invalid guest SSH public key")
        key = base64.b64decode(pub[1], validate=True)
        if len(key) != 51 or not key.startswith(b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"):
            raise RuntimeError("Invalid Ed25519 key data")
        address = next((str(ipaddress.IPv4Address(a)) for a in device["addresses"] if ":" not in a), None)
        if address is None:
            raise RuntimeError("The saved device has no Tailscale IPv4 address")
        self.save(phase="ready", verified=True)
        print(f"address {address}")
        print(f"known_hosts {self.name} {pub[0]} {pub[1]}")

    def dispose(self, generation):
        if self.state.get("generation") != generation:
            raise RuntimeError("Generation does not match the slot")
        pending = self.path.parent / f"{self.name}.{generation}.pending"
        if self.state["phase"] == "disposed":
            if pending.exists():
                print(f"Registration cleanup pending for {generation}")
            return
        instance = self.instance()
        self.check_owner(instance)
        if self.state.get("device") and not self.state.get("verified"):
            if self.state["phase"] == "disposing":
                write_record(pending, {"generation": generation, "device": self.state["device"]})
                self.save(device=None)
            else:
                self.save(verified=True)
        self.save(phase="disposing")
        if instance and instance["status"] == "Running" and self.state.get("join_attempted") and not (
            self.state.get("device") or self.state.get("expected_node")
        ):
            try:
                status = json.loads(self.guest("tailscale", "status", "--json", quiet=True))
            except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
                status = None
            peer = status.get("Self") if isinstance(status, dict) else None
            node = peer.get("ID") if isinstance(peer, dict) else None
            if isinstance(node, str) and node:
                self.save(expected_node=node)
        if instance:
            incus("delete", "--force", "local:" + self.name)
        self.revoke_key()
        if not self.state.get("device") and self.state.get("join_attempted") and not pending.exists():
            write_record(pending, {"generation": generation, "expected": self.state.get("expected_node")})
        if device := self.state.get("device"):
            self.api.remove(device)
        self.save(phase="disposed")
        if pending.exists():
            print(f"Registration cleanup pending for {generation}")


def reconcile():
    if not any(STATE.glob("*.pending")):
        return
    api = Tailnet("/run/secrets/pony-warren")
    inventory = api.devices()
    errors = []
    for name in IMAGES:
        with (STATE / (name + ".lock")).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            slot = Slot(name, STATE, api)
            for path in STATE.glob(name + ".*.pending"):
                try:
                    record = json.loads(path.read_text())
                    generation = record["generation"]
                    if slot.state.get("generation") == generation and slot.state["phase"] != "disposed":
                        continue
                    if not record.get("device"):
                        device = api.find(inventory, "pw-" + generation)
                        if not device:
                            continue
                        if record.get("expected") != device["nodeId"]:
                            if record.get("review") != device["nodeId"]:
                                print(f"Admin review required: {path.name}, candidate device {device['nodeId']}", flush=True)
                                write_record(path, {**record, "review": device["nodeId"]})
                            continue
                        record["device"] = device["nodeId"]
                        write_record(path, record)
                    if record.get("expected") != record["device"]:
                        if record.get("review") != record["device"]:
                            print(f"Admin review required: {path.name}, unconfirmed device {record['device']}", flush=True)
                            write_record(path, {**record, "review": record["device"]})
                        continue
                    api.remove(record["device"])
                    path.unlink()
                except (OSError, ValueError, KeyError, RuntimeError) as exc:
                    errors.append(f"{path.name}: {exc}")
    if errors:
        raise RuntimeError("\n".join(errors))


def run(command):
    fields = command.split()
    if not (len(fields) == 2 and fields[0] == "create-env" or
            len(fields) == 3 and fields[0] == "dispose-env" and re.fullmatch("[0-9a-f]{32}", fields[2])):
        raise ValueError("Use create-env SLOT or dispose-env SLOT GENERATION")
    action, name = fields[:2]
    if name not in IMAGES:
        raise ValueError("Choose one of " + ", ".join(IMAGES))
    os.umask(0o077)
    with (STATE / (name + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        slot = Slot(name, STATE, Tailnet("/run/secrets/pony-warren"))
        if action == "create-env":
            slot.create()
        else:
            slot.dispose(fields[2])


if __name__ == "__main__":
    try:
        run(sys.argv[1] if len(sys.argv) == 2 else "")
    except (ValueError, RuntimeError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
