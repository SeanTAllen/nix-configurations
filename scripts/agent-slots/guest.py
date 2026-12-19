"""Run the guest playbook with verified host keys and shared revisions."""

import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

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


def revision(source):
    url = f"https://github.com/{source}.git"
    # The workstation can rewrite public GitHub URLs to personal SSH aliases.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="https")
    result = subprocess.run(
        ["git", "ls-remote", "--exit-code", url, "refs/heads/main"],
        cwd="/", env=env,
        capture_output=True, text=True, timeout=30,
    )
    match = re.fullmatch(r"([0-9a-f]{40})\trefs/heads/main\n", result.stdout)
    if result.returncode or not match:
        sys.exit(f"Cannot determine the main revision of {source}")
    return match[1]


HERE = Path(__file__).resolve().parent


def run(target, *, prepare=None, check=False):
    sources = json.loads((HERE / "releases.json").read_text())["skill_sources"]
    if sources != ["ponylang/llm-skills", "SeanTAllen/agent-skills"]:
        sys.exit("Expected llm-skills followed by agent-skills in releases.json")
    revisions = {source: revision(source) for source in sources}
    for source, commit in revisions.items():
        print(f"{source}={commit}", flush=True)

    failed, deferred = [], []
    for slot in HOSTS if target == "all" else [target]:
        print(f"Checking {slot}", flush=True)
        try:
            with tempfile.TemporaryDirectory(dir="/dev/shm") as directory:
                work = Path(directory)
                pins = work / "pin"
                options = ssh_options(pins)
                key = pin(slot)
                if prepare:
                    key = prepare(slot, key, work, pins, options)
                pins.write_text(entry(slot, key))
                command = ["ansible-playbook", "-i", slot + ",", str(HERE / "site.yml"),
                           "-e", "controller_dir=" + directory,
                           "-e", json.dumps({"skill_revisions": revisions})]
                # An empty ANSIBLE_RUN_TAGS alone selects only the always tasks.
                if prepare:
                    command.extend(["--tags", "all"])
                else:
                    command.extend(["-e", "skill_policy=repair", "--tags", "skills"])
                if check:
                    command.append("--check")
                env = dict(os.environ, ANSIBLE_SSH_ARGS=shlex.join(options),
                           ANSIBLE_HOST_KEY_CHECKING="True",
                           ANSIBLE_RUN_TAGS="", ANSIBLE_SKIP_TAGS="",
                           ANSIBLE_INVENTORY_ENABLED="host_list",
                           ANSIBLE_INVENTORY_UNPARSED_FAILED="True")
                subprocess.run(command, env=env, check=True,
                               timeout=3600 if prepare else 300)
                if (work / "busy").exists():
                    deferred.append(slot)
                    print(f"{slot} deferred", flush=True)
                else:
                    print(f"{slot} complete", flush=True)
        except subprocess.TimeoutExpired:
            print(f"{slot} timed out. Check the guest before retrying.", file=sys.stderr)
            failed.append(slot)
        except (OSError, subprocess.CalledProcessError, ValueError) as error:
            print(f"{slot} failed: {error}", file=sys.stderr)
            failed.append(slot)
    if deferred:
        print("Retry when idle: " + ", ".join(deferred), file=sys.stderr)
    if failed:
        sys.exit("Failed guests: " + ", ".join(failed))
    if deferred:
        sys.exit(1)
