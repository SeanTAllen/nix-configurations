import base64
import hashlib
import json
from pathlib import Path
import signal
import sys


REGISTRY = Path("/var/lib/zulip-enrollment")
HOST_KEY = Path("/etc/ssh/ssh_host_ed25519_key.pub")
SSH_HOST = "pony-services.elephant-moth.ts.net"
PREFIX = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"


def parse_key(line):
    if len(line) > 1024 or len(line.splitlines()) != 1:
        raise ValueError("Expected one OpenSSH Ed25519 public key.")
    fields = line.split()
    if len(fields) < 2 or fields[0] != "ssh-ed25519":
        raise ValueError("Expected an OpenSSH Ed25519 public key.")
    blob = base64.b64decode(fields[1], validate=True)
    if (len(blob) != len(PREFIX) + 32 or not blob.startswith(PREFIX)
            or base64.b64encode(blob).decode() != fields[1]):
        raise ValueError("Invalid Ed25519 public key.")
    return "ssh-ed25519 " + fields[1], hashlib.sha256(blob).hexdigest()


def register(legacy):
    raw = sys.stdin.buffer.read(1025)
    if len(raw) > 1024:
        raise ValueError("Public key exceeds 1024 bytes.")
    key, identity = parse_key(raw.decode())
    host_key, _ = parse_key(HOST_KEY.read_text().strip())
    if key == legacy:
        identity = "wsl"
    else:
        try:
            (REGISTRY / identity).touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            if not (REGISTRY / identity).is_file():
                raise ValueError("Invalid registration marker.")
    print(json.dumps({"host": SSH_HOST, "host_key": host_key, "environment": identity}))


def main():
    signal.alarm(15)
    mode, legacy_file, *args = sys.argv[1:]
    legacy, _ = parse_key(Path(legacy_file).read_text().rstrip("\n"))
    if mode == "register":
        register(legacy)
    elif mode == "lookup":
        broker, algorithm, data = args
        if algorithm != "ssh-ed25519":
            return
        key, identity = parse_key(f"{algorithm} {data}")
        if key != legacy and (REGISTRY / identity).is_file():
            print(f'restrict,command="{broker} {identity}" {key}')


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
