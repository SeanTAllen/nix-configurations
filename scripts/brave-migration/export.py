import argparse
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from schema import (
    EXTENSION_ID,
    global_choices,
    lookup,
    pinned_items,
    portable_url,
    profile_directories,
    settings,
)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def bookmarks(entry, shortened):
    kind = entry.get("type")
    name = entry.get("name", "")
    if not isinstance(name, str):
        raise TypeError("invalid bookmark title")
    if kind == "folder":
        children = [bookmarks(x, shortened) for x in entry.get("children", [])]
        return {"type": kind, "name": name, "children": [x for x in children if x is not None]}
    if kind == "url":
        url = portable_url(entry.get("url"))
        if url:
            if url != entry["url"]:
                shortened.append("Bookmark · " + name)
            return {"type": kind, "name": name, "url": url}
    return None


def extension_list(folder, prefs):
    secure = (
        read(folder / "Secure Preferences") if (folder / "Secure Preferences").is_file() else {}
    )
    registry = {
        **lookup(prefs, "extensions.settings", {}),
        **lookup(secure, "extensions.settings", {}),
    }
    pinned = lookup(prefs, "extensions.pinned_extensions", [])
    result = []
    for key, entry in registry.items():
        if not EXTENSION_ID.fullmatch(key) or entry.get("from_webstore") is not True:
            continue
        if entry.get("location") not in (1, 2, 3, 6, 7, 9):
            continue
        version_dir = str(entry.get("path", "")).replace("\\", "/").split("/")[-1]
        if not re.fullmatch(r"[0-9][0-9._]*", version_dir):
            continue
        directory = folder / "Extensions" / key / version_dir
        if not (directory / "manifest.json").is_file():
            raise ValueError("registered store extension missing its manifest")
        manifest = read(directory / "manifest.json")
        name = manifest["name"]
        if name.startswith("__MSG_") and name.endswith("__"):
            msg = name[6:-2].lower()
            for lang in ("en", "en_US", "en_GB", manifest.get("default_locale", "")):
                if re.fullmatch(r"[a-zA-Z0-9_-]+", lang):
                    messages = directory / "_locales" / lang / "messages.json"
                    if messages.is_file():
                        translated = {k.lower(): v for k, v in read(messages).items()}.get(
                            msg, {}
                        ).get("message")
                        if translated:
                            name = translated
                            break
            if name.startswith("__MSG_"):
                name = key
        result.append(
            {
                "id": key,
                "name": name,
                "enabled": entry.get("state", 1) == 1 and not entry.get("disable_reasons"),
                "pinned": key in pinned,
                "theme": "theme" in manifest,
            }
        )
    return sorted(result, key=lambda e: e["name"].casefold())


def public_kagi(data):
    address = data.get("url")
    if data.get("short_name") != "Kagi" or not isinstance(address, str):
        return False
    try:
        url = urlsplit(address)
    except ValueError:
        return False
    return (
        url.scheme == "https"
        and url.netloc == "kagi.com"
        and url.path == "/search"
        and parse_qs(url.query).get("q") == ["{searchTerms}"]
    )


def profile(folder, name):
    p = read(folder / "Preferences")
    shortened = []
    links = []
    for x in lookup(p, "custom_links.list", []):
        if x.get("isMostVisited") is not False or not isinstance(x.get("title"), str):
            continue
        url = portable_url(x.get("url"))
        if url:
            if url != x["url"]:
                shortened.append("Pinned site · " + x["title"])
            links.append({"url": url, "title": x["title"], "isMostVisited": False})
    roots = read(folder / "Bookmarks")["roots"] if (folder / "Bookmarks").is_file() else {}
    engines = {}
    manual_search = []
    for label, path in [
        ("Regular", "default_search_provider_data.mirrored_template_url_data"),
        ("Private", "brave.default_private_search_provider_data"),
    ]:
        data = lookup(p, path, {})
        if isinstance(data, dict):
            data = data.get("template_url_data", data)
            if isinstance(data, dict) and isinstance(data.get("short_name"), str):
                engines[label] = data["short_name"]
                prepopulated = data.get("prepopulate_id")
                builtin = (
                    type(prepopulated) is int and prepopulated > 0 and data["short_name"] != "Kagi"
                )
                if not builtin and not public_kagi(data):
                    manual_search.append(label)
    extensions = extension_list(folder, p)
    return {
        "name": name,
        "settings": settings(p),
        "links": links,
        "engines": engines,
        "manual_search": manual_search,
        "bookmarks": {
            k: bookmarks(v, shortened)
            for k, v in roots.items()
            if k in ("bookmark_bar", "other", "synced")
        },
        "extensions": extensions,
        "pins": pinned_items(p, extensions),
        "shortened": shortened,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Export portable Brave choices from a closed Windows profile root under WSL."
    )
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("recipients", nargs="+")
    args = parser.parse_args()
    source, output, recipients = args.source, args.output, args.recipients
    state = read(source / "Local State")
    info = state["profile"]["info_cache"]
    directories = profile_directories(info)
    preferred = profile_directories(state["profile"].get("profiles_order") or directories)
    if set(preferred) - set(directories):
        raise ValueError("Profile order refers to an unknown profile")
    directories = preferred + [name for name in directories if name not in preferred]
    records = []
    for directory in directories:
        folder = source / directory
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("Missing or linked profile directory")
        records.append(dict(profile(folder, info[directory]["name"]), directory=directory))
    last = state["profile"].get("last_used")
    if last not in directories:
        last = directories[0]
    args = ["age", "--encrypt"]
    for r in recipients:
        args.extend(["--recipient", r])
    os.umask(0o077)
    with tempfile.NamedTemporaryFile(dir=Path(output).parent) as f:
        subprocess.run(
            args,
            input=json.dumps(
                {
                    "version": 2,
                    "settings_revision": 2,
                    "last_used": last,
                    "profiles": records,
                    "global": global_choices(state),
                },
                ensure_ascii=False,
            ).encode(),
            stdout=f,
            check=True,
        )
        f.flush()
        os.fsync(f.fileno())
        os.link(f.name, output)
    print(
        "Exported",
        len(records),
        "profiles.",
        "Pinned sites:",
        [len(p["links"]) for p in records],
        "Store items:",
        [len(p["extensions"]) for p in records],
    )


if __name__ == "__main__":
    main()
