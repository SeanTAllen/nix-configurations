"""Stage or select the pinned Linux release on an enrolled guest."""

import hashlib
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile

VERSION = "0.3.1"
DIGEST = "a11d0dd9775a1e3b6e4beb818cd53d9430675287c8c78117ab9d234ea7a35104"
NAME = "zulip-mention-listener"
ROOT = Path.home() / ".local/share" / NAME
CURRENT = ROOT / "current"
TARGET = ROOT / VERSION


def require_idle(phase):
    names = subprocess.check_output(
        ["ps", "-u", str(os.getuid()), "-o", "comm="], text=True,
    ).splitlines()
    if not names:
        sys.exit("Cannot determine whether the guest is idle.")
    # Linux truncates the listener's process name to 15 characters.
    if any(name.startswith(("claude", "codex", "agy", "zulip-"))
           for name in names):
        if phase == "activate":
            print("Skills verified. Listener selection deferred.", file=sys.stderr)
        print("busy")
        sys.exit(75)


def selected():
    if ROOT.resolve(strict=True) != ROOT:
        sys.exit(f"Expected a real installation directory at {ROOT}")
    version = os.readlink(CURRENT)
    if (version not in ("0.3.0", VERSION) or (ROOT / version).is_symlink()
            or not (ROOT / version).is_dir()):
        sys.exit(f"Unexpected listener selection at {CURRENT}: {version}")
    return version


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


def check(directory):
    subprocess.run([directory / "bin" / NAME, "--help"], check=True,
                   stdout=subprocess.DEVNULL, timeout=5)


def prepare():
    selected()
    asset = f"{NAME}-{VERSION}-linux-x64-musl.tar.gz"
    url = f"https://github.com/SeanTAllen/{NAME}/releases/download/{VERSION}/{asset}"
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        archive = Path(tmp) / asset
        subprocess.run(["curl", "-qfsSL", "--proto", "=https", "--max-time",
                        "60", "-o", archive, url], check=True)
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != DIGEST:
                sys.exit(f"Wrong SHA-256 digest for {asset}")
        with tarfile.open(archive, "r:gz") as package:
            package.extractall(tmp, filter="data")
        staged = Path(tmp) / NAME
        if TARGET.is_symlink():
            sys.exit(f"Unexpected link at {TARGET}")
        if TARGET.exists():
            if contents(TARGET) != contents(staged):
                sys.exit(f"Installed files differ from the release at {TARGET}")
        else:
            staged.rename(TARGET)
        check(TARGET)
    require_idle("prepare")


def interrupted(signum, frame):
    sys.exit(f"Activation interrupted by {signal.Signals(signum).name}.")


def activate(previous):
    if selected() != previous:
        sys.exit("Listener selection changed during the update.")
    require_idle("activate")
    if previous == VERSION:
        check(CURRENT)
        return
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        link = Path(tmp) / "next"
        rollback = Path(tmp) / "previous"
        link.symlink_to(VERSION)
        rollback.symlink_to(previous)
        signal.signal(signal.SIGTERM, interrupted)
        signal.signal(signal.SIGHUP, interrupted)
        try:
            link.replace(CURRENT)
            if selected() != VERSION:
                sys.exit("Cannot verify the new listener selection.")
            check(CURRENT)
        except BaseException:
            if not link.is_symlink():
                rollback.replace(CURRENT)
                print(f"Restored listener {previous}.", file=sys.stderr)
            raise


def main():
    action = sys.argv[1]
    if action == "start":
        require_idle(action)
        print(selected())
    elif action == "prepare":
        prepare()
    elif action == "activate":
        activate(sys.argv[2])
        print("updated" if sys.argv[2] != VERSION or sys.argv[3] else "already current")
    else:
        sys.exit("Unknown listener update step.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, tarfile.TarError) as error:
        sys.exit(str(error))
