import argparse
import ctypes
import fcntl
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path

from schema import (
    BUILTIN_ENGINES,
    DIRECTORIES,
    EXTENSION_ID,
    assign,
    global_choices,
    profile_directories,
    settings,
    web_url,
)

HOST_KEY = "/var/lib/sops-nix/key.txt"
MARKER = ".dolly-brave-import-v1"
GUIDS = {
    "bookmark_bar": "00000000-0000-4000-a000-000000000002",
    "other": "00000000-0000-4000-a000-000000000003",
    "synced": "00000000-0000-4000-a000-000000000004",
}


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text(value):
    require(isinstance(value, str), "Invalid text in transfer")
    return value


def build_bookmarks(roots):
    require(isinstance(roots, dict) and roots.keys() <= GUIDS.keys(), "Invalid bookmark roots")
    next_id = 4

    def node(entry, root=None):
        nonlocal next_id
        kind = entry["type"]
        if root:
            i = list(GUIDS).index(root) + 1
        else:
            i = next_id
            next_id += 1
        result = {
            "id": str(i),
            "name": text(entry["name"]),
            "type": kind,
            "guid": GUIDS[root] if root else str(uuid.uuid4()),
            "date_added": "0",
        }
        if kind == "url" and not root:
            require(web_url(entry["url"]), "Invalid bookmark URL")
            result["url"] = entry["url"]
        else:
            require(
                kind == "folder" and isinstance(entry["children"], list), "Invalid bookmark folder"
            )
            result["children"] = [node(child) for child in entry["children"]]
            result["date_modified"] = "0"
        return result

    result = {}
    for root in GUIDS:
        default = {"type": "folder", "name": root, "children": []}
        result[root] = node(roots.get(root, default), root)
    return {"roots": result, "version": 1}


def restore_page(profile):
    escape = html.escape
    rows = []
    for e in profile["extensions"]:
        require(EXTENSION_ID.fullmatch(e["id"]), "Invalid extension ID")
        for flag in ("enabled", "pinned", "theme"):
            require(type(e[flag]) is bool, "Invalid extension flag")
        notes = []
        if not e["enabled"]:
            notes.append("disabled on Windows")
        if e["pinned"]:
            notes.append("pinned to toolbar")
        if e["theme"]:
            notes.append("browser theme")
        hint = " · " + ", ".join(notes) if notes else ""
        rows.append(
            '<li><a href="https://chromewebstore.google.com/detail/'
            + e["id"]
            + '">'
            + escape(text(e["name"]))
            + "</a>"
            + hint
            + "</li>"
        )
    engines = [
        f"<li>{k} window · {escape(text(profile['engines'][k]))}</li>"
        for k in ("Regular", "Private")
        if k in profile["engines"]
    ]
    shortened = [f"<li>{escape(text(label))}</li>" for label in profile.get("shortened", [])]
    return (
        "<!doctype html><meta charset=utf-8><meta name=referrer content=no-referrer>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        "<style>html{color-scheme:light dark;font:17px/1.6 system-ui}body{max-width:42rem;margin:8vh auto;padding:0 1rem}li{margin:.5em 0}</style>"
        "<title>Finish Brave setup</title><h1>"
        + escape(profile["name"])
        + "</h1><h2>Extensions and theme</h2><p>Open each enabled item’s store listing in this profile and choose Add to Brave. "
        "Toolbar pins are marked below. Disabled items are listed for reference.</p><ul>"
        + "".join(rows)
        + "</ul>"
        + (
            "<h2>Search engines</h2><p>Windows used these selections. Kagi requires a separate sign-in on Dolly.</p><ul>"
            + "".join(engines)
            + "</ul>"
            if engines
            else ""
        )
        + (
            "<h2>Check these destinations</h2><p>The transfer kept the page address and omitted unrecognized query or fragment values.</p><ul>"
            + "".join(shortened)
            + "</ul>"
            if shortened
            else ""
        )
    )


def records_by_directory(data):
    version = data.get("version")
    profiles = data.get("profiles")
    require(type(version) is int and isinstance(profiles, list), "Unsupported transfer")
    if version == 1 and len(profiles) == len(DIRECTORIES):
        directories = DIRECTORIES
    elif version == 2:
        directories = profile_directories(p["directory"] for p in profiles)
    else:
        raise ValueError("Unsupported transfer")
    return dict(zip(directories, profiles, strict=True))


def render(root, data):
    records = records_by_directory(data)
    last = data.get("last_used", next(iter(records)))
    require(last in records, "Unknown last-used profile")
    cache = {}
    for directory, profile in records.items():
        dest = root / directory
        dest.mkdir(mode=0o700)
        name = text(profile["name"])
        prefs = settings(profile["settings"])
        assign(prefs, "profile.name", name)
        assign(prefs, "profile.using_default_name", False)
        links = []
        for link in profile["links"]:
            require(
                link.get("isMostVisited") is False and web_url(link["url"]), "Invalid pinned site"
            )
            links.append({"url": link["url"], "title": text(link["title"]), "isMostVisited": False})
        if links:
            assign(prefs, "custom_links.list", links)
            assign(prefs, "custom_links.initialized", True)
        if "pins" in profile:
            pins = profile["pins"]
            eligible = {item["id"] for item in profile["extensions"] if not item["theme"]}
            require(
                isinstance(pins, list)
                and all(isinstance(pin, str) and pin in eligible for pin in pins)
                and len(set(pins)) == len(pins),
                "Invalid ordered extension pins",
            )
            if pins:
                assign(prefs, "extensions.pinned_extensions", pins)
        write_json(dest / "Preferences", prefs)
        write_json(dest / "Bookmarks", build_bookmarks(profile["bookmarks"]))
        (dest / "Finish setup.html").write_text(restore_page(profile), encoding="utf-8")
        avatar = prefs.get("profile", {}).get("avatar_index", 0)
        cache[directory] = {
            "name": name,
            "is_using_default_name": False,
            "avatar_icon": f"chrome://theme/IDR_PROFILE_AVATAR_{avatar}",
        }
    local = {"profile": {"info_cache": cache, "last_used": last, "profiles_order": list(records)}}
    proposed = data.get("global", {})
    tree = {}
    for key, val in proposed.items():
        assign(tree, key, val)
    require(global_choices(tree) == proposed, "Invalid browser-wide preference")
    for key, val in proposed.items():
        assign(local, key, val)
    write_json(root / "Local State", local)
    (root / "First Run").touch()
    (root / MARKER).touch()


def exchange(a, b):
    lib = ctypes.CDLL(None, use_errno=True)
    if lib.renameat2(-100, os.fsencode(a), -100, os.fsencode(b), 2) != 0:
        err = ctypes.get_errno()
        raise OSError(err, f"Cannot atomically exchange Brave directories: {os.strerror(err)}")


def closed(root):
    require(not root.is_symlink(), "Refusing to change a symlinked Brave directory")
    require(not os.path.lexists(root / "SingletonLock"), "Close Brave completely before continuing")


def configure_search(root, records):
    request = {}
    for directory, profile in records.items():
        contexts = {}
        for label in ("Regular", "Private"):
            name = profile.get("engines", {}).get(label)
            if (
                label not in profile.get("manual_search", [])
                and isinstance(name, str)
                and (name in BUILTIN_ENGINES or (label == "Regular" and name == "Kagi"))
            ):
                contexts[label] = name
            else:
                print(
                    f"{directory}: set {label.lower()} search manually (source choice missing or unsupported).",
                    flush=True,
                )
        if contexts:
            request[directory] = contexts
    if not request:
        return
    with tempfile.TemporaryDirectory(prefix="dolly-search-settings-") as tmp:
        directory = Path(tmp)
        with zipfile.ZipFile(sys.argv[0]) as bundle:
            for name in ("native_search.py", "gui_job.py", "settings-runtime.nix"):
                (directory / name).write_bytes(bundle.read(name))
        write_json(directory / "request", request)
        runtime = subprocess.run(
            [
                "nix",
                "build",
                "--no-link",
                "--print-out-paths",
                "--impure",
                "--expr",
                (directory / "settings-runtime.nix").read_text(),
            ],
            check=True,
            stdout=subprocess.PIPE,
            text=True,
        ).stdout.strip()
        command = [
            str(Path(runtime) / "bin/dolly-brave-settings"),
            str(directory / "gui_job.py"),
            str(root),
            str(directory / "request"),
            str(directory / "journal"),
        ]
        for mode in ("apply", "verify"):
            subprocess.run([*command, mode], check=True)


def install(root, backup, data):
    closed(root)
    if root.exists():
        require(
            root.is_dir() and not (root / MARKER).exists(),
            "Already imported or destination is not a directory",
        )
    require(
        not os.path.lexists(backup),
        f"Backup already exists: {backup}. Use resume if this is an interrupted or rolled-back import.",
    )
    stage = Path(tempfile.mkdtemp(prefix=".dolly-stage-", dir=root.parent))
    try:
        render(stage, data)
        if data.get("settings_revision") == 2:
            configure_search(stage, records_by_directory(data))
            local_path = stage / "Local State"
            local = json.loads(local_path.read_bytes())
            profiles = records_by_directory(data)
            local["profile"]["last_used"] = data.get("last_used", next(iter(profiles)))
            local["profile"]["profiles_order"] = list(profiles)
            write_json(local_path, local)
        closed(root)
        if root.exists():
            stage.rename(backup)
            try:
                exchange(backup, root)
            except OSError:
                backup.rename(stage)
                raise
            print("Previous Brave data preserved at", backup)
        else:
            stage.rename(root)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    print(
        "Imported profiles. Open Brave normally. Run the same file with extensions for per-profile setup."
    )


def undo(root, backup):
    closed(root)
    if (root / MARKER).is_file():
        closed(backup)
        if backup.exists():
            require(backup.is_dir(), "Previous data directory is invalid")
            exchange(root, backup)
        else:
            root.rename(backup)
        print("Rolled back. Imported data preserved at", backup)
    elif (backup / MARKER).is_file():
        print(
            "The previous data is already in place. The staged or previously imported data is at",
            backup,
        )
    else:
        raise ValueError("No import to roll back")


def resume(root, backup):
    closed(root)
    closed(backup)
    require((backup / MARKER).is_file(), "There is no staged import to resume")
    if root.exists():
        require(
            root.is_dir() and not (root / MARKER).exists(),
            "The destination must be the original profile root",
        )
        exchange(backup, root)
    else:
        backup.rename(root)
    print("The imported profiles are active.")


def main():
    parser = argparse.ArgumentParser(
        description="Restore Brave profiles on NixOS. Close Brave before installing, resuming or rolling back."
    )
    parser.add_argument(
        "action",
        nargs="?",
        choices=("install", "extensions", "rollback", "resume"),
        default="install",
    )
    parser.add_argument(
        "--identity", type=Path, help="Use a readable age identity instead of Dolly's host key"
    )
    args = parser.parse_args()
    require(os.geteuid() != 0, "Run as your normal user. Only age decryption may need sudo.")
    os.umask(0o077)
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    require(config.is_absolute(), "XDG_CONFIG_HOME must be an absolute directory")
    root = config / "BraveSoftware/Brave-Browser"
    backup = root.with_name(root.name + ".before-dolly-import")
    if args.action == "extensions":
        require((root / MARKER).is_file(), "The imported profiles are not active")
        local = json.loads((root / "Local State").read_bytes())
        for d in profile_directories(local["profile"]["info_cache"]):
            if not (root / d / "Finish setup.html").is_file():
                continue
            subprocess.Popen(
                ["brave", "--profile-directory=" + d, (root / d / "Finish setup.html").as_uri()],
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return
    root.parent.mkdir(parents=True, exist_ok=True)
    with (root.parent / ".dolly-import.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "rollback":
            undo(root, backup)
            return
        if args.action == "resume":
            resume(root, backup)
            return
        closed(root)
        with zipfile.ZipFile(sys.argv[0]) as archive:
            ciphertext = archive.read("profiles.age")
        if args.identity:
            cmd = ["age", "-d", "-i", str(args.identity)]
        else:
            cmd = ["sudo", "--", "age", "-d", "-i", HOST_KEY]
        result = subprocess.run(cmd, input=ciphertext, stdout=subprocess.PIPE, check=True)
        install(root, backup, json.loads(result.stdout))


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.CalledProcessError,
        zipfile.BadZipFile,
    ) as e:
        sys.exit(str(e))
