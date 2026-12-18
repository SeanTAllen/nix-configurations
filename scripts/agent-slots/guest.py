"""SSH host keys and connection options for the permanent Pony guests."""

from pathlib import Path
import subprocess

HOSTS = {
    "agent-host-1a": "agent-host-1",
    "agent-host-2a": "agent-host-2",
    "agent-host-2b": "agent-host-2",
    "agent-host-4a": "agent-host-4",
    "agent-host-4b": "agent-host-4",
}
KNOWN = Path.home() / ".ssh/known_hosts"


def pin(name):
    result = subprocess.run(["ssh-keygen", "-F", name, "-f", KNOWN],
                            capture_output=True, text=True)
    if result.returncode == 1 and not result.stdout and not result.stderr:
        return None
    result.check_returncode()
    records = [line.split() for line in result.stdout.splitlines() if not line.startswith("#")]
    keys = [row[2] for row in records if len(row) >= 3 and row[1] == "ssh-ed25519"]
    if any(len(row) >= 4 and row[0] == "@revoked" and row[3] in keys for row in records):
        raise ValueError(f"Revoked SSH host key for {name}")
    if len(keys) != 1:
        raise ValueError(f"Expected one trusted ED25519 key for {name} in {KNOWN}")
    return keys[0]


def entry(name, key):
    if not key or len(key.split()) != 1:
        raise ValueError(f"Missing SSH host key for {name}")
    line = f"{name} ssh-ed25519 {key}\n"
    subprocess.run(["ssh-keygen", "-lf", "-"], input=line, text=True,
                   stdout=subprocess.DEVNULL, check=True)
    return line


def ssh_options(pins):
    return ["-F", "/dev/null", "-oBatchMode=yes", "-oForwardAgent=no",
            "-oControlPath=none", "-oStrictHostKeyChecking=yes",
            "-oGlobalKnownHostsFile=/dev/null", "-oHostKeyAlgorithms=ssh-ed25519",
            "-oUserKnownHostsFile=" + str(pins)]
