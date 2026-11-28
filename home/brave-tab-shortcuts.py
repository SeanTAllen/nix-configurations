import json
import os
import re
import sys
import tempfile
from pathlib import Path


# Brave's select-previous-tab and select-next-tab commands, in tab strip order.
SHORTCUTS = {
    "34017": "Meta+Control+ArrowLeft",
    "34016": "Meta+Control+ArrowRight",
}


def require_closed(root):
    if os.path.lexists(root / "SingletonLock"):
        raise ValueError("Quit Brave and keep it closed while applying shortcuts")


def read_object(data):
    obj = json.loads(data)
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object")
    return obj


def key_combination(shortcut):
    *modifiers, key = shortcut.split("+")
    return frozenset(modifiers), key


def updated_preferences(original):
    prefs = read_object(original)
    brave = prefs.get("brave", {})
    if not isinstance(brave, dict):
        raise ValueError("Invalid brave preferences")
    accelerators = brave.get("accelerators")
    if accelerators is None:
        raise ValueError("Open this profile in Brave once, quit Brave, and rerun")
    if not isinstance(accelerators, dict) or any(
        not re.fullmatch(r"[0-9]+", cmd)
        or not isinstance(keys, list)
        or not all(isinstance(key, str) for key in keys)
        for cmd, keys in accelerators.items()
    ):
        raise ValueError("Invalid Brave accelerator preferences")

    changed = False
    for command, chord in SHORTCUTS.items():
        combination = key_combination(chord)
        for other, keys in accelerators.items():
            if other != command and combination in map(key_combination, keys):
                raise ValueError(f"{chord} already belongs to command {other}")
        keys = accelerators.setdefault(command, [])
        if combination not in map(key_combination, keys):
            keys.append(chord)
            changed = True
    if changed:
        return json.dumps(prefs, ensure_ascii=False, separators=(",", ":")).encode()
    return original


def install(root):
    require_closed(root)
    state = read_object((root / "Local State").read_bytes())
    metadata = state.get("profile")
    profiles = metadata.get("info_cache") if isinstance(metadata, dict) else None
    if not isinstance(profiles, dict) or not profiles:
        raise ValueError("No registered Brave profiles found")

    updates = []
    for name in profiles:
        if name in {"Guest Profile", "System Profile"}:
            continue
        if not re.fullmatch(r"Default|Profile [1-9][0-9]*", name):
            raise ValueError("Unexpected Brave profile directory in Local State")
        path = root / name / "Preferences"
        if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
            raise ValueError(f"{name}: expected an ordinary Preferences file")
        original = path.read_bytes()
        try:
            updated = updated_preferences(original)
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
        if updated != original:
            updates.append((path, original, updated))

    for path, original, updated in updates:
        output = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        tmp = Path(output.name)
        try:
            with output:
                output.write(updated)
            require_closed(root)
            if path.read_bytes() != original:
                raise ValueError(f"{path.parent.name}: Preferences changed during setup")
            os.replace(tmp, path)
            print(f"Updated {path.parent.name}")
        finally:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    config = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not config.is_absolute():
        config = Path.home() / ".config"
    try:
        install(config / "BraveSoftware" / "Brave-Browser")
    except (OSError, ValueError) as error:
        sys.exit(f"brave-tab-shortcuts: {error}")
