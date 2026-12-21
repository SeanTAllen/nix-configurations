import json
import os
import pathlib
import re
import subprocess
import sys

import pydantic_core


web_url = pydantic_core.SchemaValidator(
    pydantic_core.core_schema.url_schema(strict=True, allowed_schemes=["http", "https"])
)


def read_url(stream):
    line = stream.readline(65537)
    if len(line) > 65536 or not line.endswith(b"\n"):
        raise ValueError
    url = line[:-1].decode("utf-8")
    if not url.isprintable() or any(c.isspace() for c in url):
        raise ValueError
    web_url.validate_python(url)
    return url


def profile_directory(name):
    config = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config")
    root = config / "BraveSoftware" / "Brave-Browser"
    state = json.loads((root / "Local State").read_text(encoding="utf-8"))
    matches = [directory for directory, entry in state["profile"]["info_cache"].items()
               if entry.get("name") == name]
    if len(matches) != 1:
        raise ValueError
    directory = matches[0]
    if not re.fullmatch(r"Default|Profile [0-9]+", directory) or not (root / directory / "Preferences").is_file():
        raise ValueError
    return directory


def dispatch(name, niri, brave):
    try:
        url = read_url(sys.stdin.buffer)
    except ValueError:
        return "Expected a single HTTP or HTTPS URL."
    try:
        directory = profile_directory(name)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return f"Cannot identify the {name} Brave profile on the host."
    try:
        subprocess.run([niri, "msg", "action", "spawn", "--", brave,
                        f"--profile-directory={directory}", "--", url],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return "Could not dispatch the link to the host's niri session."
    return "OK"


if __name__ == "__main__":
    print(dispatch(*sys.argv[1:]), flush=True)
