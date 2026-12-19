"""Stage or select the pinned Linux release on an enrolled guest."""

import hashlib
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile

NAME = "zulip-mention-listener"
ROOT = Path.home() / ".local/share" / NAME
CURRENT = ROOT / "current"


def version(value):
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", value):
        sys.exit(f"Unexpected listener version: {value}")
    return tuple(map(int, value.split(".")))


def selected(desired):
    if ROOT.resolve() != ROOT:
        sys.exit(f"Expected a real installation directory at {ROOT}")
    if not CURRENT.is_symlink() and not CURRENT.exists():
        return "none"
    previous = os.readlink(CURRENT)
    if (version(previous) > version(desired) or (ROOT / previous).is_symlink()
            or not (ROOT / previous).is_dir()):
        sys.exit(f"Unexpected listener selection at {CURRENT}: {previous}")
    return previous


def contents(directory):
    files = {}
    for child in directory.iterdir():
        mode = child.lstat().st_mode
        if stat.S_ISDIR(mode):
            value = contents(child)
        elif stat.S_ISREG(mode):
            with child.open("rb") as stream:
                value = hashlib.file_digest(stream, "sha256").digest()
        else:
            sys.exit(f"Unexpected listener file at {child}")
        files[child.name] = (mode, value)
    return directory.stat().st_mode, files


def verify_layout(directory):
    codex = directory / "bin/zulip-codex"
    if not codex.is_file() or not os.access(codex, os.X_OK):
        sys.exit(f"Missing executable at {codex}")
    for name in (".claude-plugin/plugin.json", "hooks/hooks.json", "monitors/monitors.json"):
        if not (directory / name).is_file():
            sys.exit(f"Missing Claude plugin file: {name}")


def check(directory):
    subprocess.run([directory / "bin" / NAME, "--help"], check=True,
                   stdout=subprocess.DEVNULL, timeout=5)


def prepare(desired, digest):
    target = ROOT / desired
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    asset = f"{NAME}-{desired}-linux-x64-musl.tar.gz"
    url = f"https://github.com/SeanTAllen/{NAME}/releases/download/{desired}/{asset}"
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        archive = Path(tmp) / asset
        subprocess.run(["curl", "-qfsSL", "--proto", "=https", "--max-time",
                        "60", "-o", archive, url], check=True)
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                sys.exit(f"Wrong SHA-256 digest for {asset}")
        with tarfile.open(archive, "r:gz") as package:
            package.extractall(tmp, filter="data")
        staged = Path(tmp) / NAME
        verify_layout(staged)
        if target.is_symlink():
            sys.exit(f"Unexpected link at {target}")
        if target.exists():
            if contents(target) != contents(staged):
                sys.exit(f"Installed files differ from the release at {target}")
        else:
            staged.rename(target)
            print("changed")
        check(target)


def interrupted(signum, frame):
    sys.exit(f"Activation interrupted by {signal.Signals(signum).name}.")


def activate(desired, previous):
    if selected(desired) != previous:
        sys.exit("Listener selection changed during the update.")
    if previous == desired:
        check(CURRENT)
        return
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        link = Path(tmp) / "next"
        rollback = Path(tmp) / "previous"
        link.symlink_to(desired)
        if previous != "none":
            rollback.symlink_to(previous)
        signal.signal(signal.SIGTERM, interrupted)
        signal.signal(signal.SIGHUP, interrupted)
        try:
            link.replace(CURRENT)
            if selected(desired) != desired:
                sys.exit("Cannot verify the new listener selection.")
            check(CURRENT)
        except BaseException:
            if not link.is_symlink():
                if previous == "none":
                    CURRENT.unlink()
                else:
                    rollback.replace(CURRENT)
                print(f"Restored listener {previous}.", file=sys.stderr)
            raise


def main():
    action, desired, arg = sys.argv[1:]
    version(desired)
    previous = selected(desired)
    if action == "activate":
        activate(desired, arg)
        if previous != desired:
            print("changed")
        return
    if action == "prepare":
        prepare(desired, arg)
    elif action != "check":
        sys.exit("Unknown listener update step.")
    if previous != desired:
        print("changed")
    print(previous)


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, tarfile.TarError) as error:
        sys.exit(str(error))
