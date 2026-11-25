import json
import os
import pathlib
import subprocess
import sys
import tempfile

base = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base))
import install

DIRECTORIES = ("Profile 4", "Default")
temporary = tempfile.TemporaryDirectory(prefix="brave-transfer-test-")
t = pathlib.Path(temporary.name)
gui = os.environ.get("BRAVE_MIGRATION_GUI") == "1"
(t / "source").mkdir()
names = ["Example", "Example project"]


def write(p, v):
    p.write_text(json.dumps(v))


write(
    t / "source/Local State",
    {
        "background_mode": {"enabled": False},
        "brave": {"ad_block": {"custom_filters": "example.invalid##.synthetic"}},
        "profile": {
            "last_used": "Profile 4",
            "profiles_order": list(DIRECTORIES),
            "info_cache": dict(
                zip(DIRECTORIES, [{"name": n, "user_name": "AUTH-SECRET"} for n in names])
            ),
        },
    },
)
ext = "a" * 32
second = "b" * 32
orders = [[second, ext], [ext, second]]
for i, d in enumerate(DIRECTORIES):
    src = t / "source" / d
    src.mkdir()
    pr = {
        "profile": {
            "name": names[i],
            "password_hash_data_list": ["AUTH-SECRET"],
            "content_settings": {
                "exceptions": {
                    "trackers": {
                        "*,*": {"setting": 2},
                        "https://AUTH-SECRET.invalid,*": {"setting": 1},
                    }
                }
            },
        },
        "ntp": {"custom_links_visible": True, "shortcust_visible": True},
        "brave": {"show_side_panel_button": bool(i)},
        "custom_links": {
            "list": [
                {
                    "title": "AUTH-SECRET",
                    "url": "https://example.invalid/from-history",
                    "isMostVisited": True,
                },
                {
                    "title": "AUTH-SECRET",
                    "url": "https://example.invalid/?access_token=AUTH-SECRET",
                    "isMostVisited": False,
                },
                {
                    "title": "Fixture pin " + str(i),
                    "url": f"https://example.invalid/site{i}#AUTH-SECRET",
                    "isMostVisited": False,
                },
            ]
        },
        "extensions": {"pinned_extensions": orders[i]},
        "browser": {"window_placement": {"x": "AUTH-SECRET"}},
    }
    if gui:
        provider = (
            ("Kagi", "https://kagi.com/search?q={searchTerms}", 0)
            if i == 0
            else ("DuckDuckGo", "https://duckduckgo.com/?q={searchTerms}", 501)
        )
        pr["default_search_provider_data"] = {
            "mirrored_template_url_data": dict(
                zip(("short_name", "url", "prepopulate_id"), provider)
            )
        }
        pr["brave"]["default_private_search_provider_data"] = {
            "short_name": "Brave" if i == 0 else "Unrecognized example",
            "prepopulate_id": 550 if i == 0 else 0,
            "url": "not used" if i == 0 else "https://[bad-host",
        }
    write(src / "Preferences", pr)
    write(
        src / "Secure Preferences",
        {
            "extensions": {
                "settings": {
                    item: {
                        "location": 1,
                        "state": 1,
                        "path": "1.0_0",
                        "from_webstore": True,
                        "ignored": "AUTH-SECRET",
                    }
                    for item in orders[i]
                }
            }
        },
    )
    for item in orders[i]:
        ed = src / "Extensions" / item / "1.0_0"
        ed.mkdir(parents=True)
        write(ed / "manifest.json", {"name": "Extension " + item[0]})
    for x in ["Cookies", "History", "Login Data", "Top Sites"]:
        (src / x).write_text("AUTH-SECRET")
    write(
        src / "Bookmarks",
        {
            "sync_metadata": "AUTH-SECRET",
            "roots": {
                "bookmark_bar": {
                    "name": "toolbar",
                    "type": "folder",
                    "children": [
                        {
                            "name": "Fixture mark " + str(i),
                            "type": "url",
                            "url": f"https://example.invalid/bookmark{i}#AUTH-SECRET",
                            "date_last_used": "AUTH-SECRET",
                        }
                    ],
                }
            },
        },
    )


def run(*argv, env=None, good=True):
    p = subprocess.run(list(map(str, argv)), capture_output=True, env=env, check=False)
    if (p.returncode == 0) != good:
        raise AssertionError((p.returncode, p.stderr.decode()[-1500:]))
    return p.stdout


key = t / "key"
bad = t / "wrong"
for k in [key, bad]:
    run("age-keygen", "-o", k)
recipient = run("age-keygen", "-y", key).decode().strip()
run(sys.executable, base / "export.py", t / "source", t / "payload", recipient)
raw = run("age", "-d", "-i", key, t / "payload")
assert b"AUTH-SECRET" not in raw
for i, p in enumerate(json.loads(raw)["profiles"]):
    assert p["name"] == names[i] and p["links"] == [
        {
            "title": "Fixture pin " + str(i),
            "url": f"https://example.invalid/site{i}",
            "isMostVisited": False,
        }
    ]
    assert p["settings"]["brave"]["show_side_panel_button"] is bool(i)
    assert p["pins"] == orders[i] and all(item["pinned"] for item in p["extensions"])
run(sys.executable, base / "pack.py", t / "payload", t / "transfer.pyz")
env = dict(os.environ, XDG_CONFIG_HOME=str(t / "config"))
root = t / "config/BraveSoftware/Brave-Browser"
root.mkdir(parents=True)
(root / "prior").write_bytes(b"existing local data")


def cli(action="install", *, identity=key, app=None, good=True):
    return run(
        sys.executable,
        app or t / "transfer.pyz",
        action,
        "--identity",
        identity,
        env=env,
        good=good,
    )


invalid_env = dict(env, XDG_CONFIG_HOME="relative", HOME=str(t / "synthetic-home"))
run(sys.executable, t / "transfer.pyz", "install", "--identity", key, env=invalid_env, good=False)
assert not (pathlib.Path.cwd() / "relative" / "BraveSoftware").exists()
if not gui:
    empty_env = dict(env, XDG_CONFIG_HOME="", HOME=str(t / "synthetic-home"))
    run(sys.executable, t / "transfer.pyz", "install", "--identity", key, env=empty_env)
    new_root = t / "synthetic-home/.config/BraveSoftware/Brave-Browser"
    assert (new_root / install.MARKER).is_file()
    run(sys.executable, t / "transfer.pyz", "rollback", env=empty_env)
    assert not new_root.exists()
    run(sys.executable, t / "transfer.pyz", "resume", env=empty_env)
    assert (new_root / install.MARKER).is_file()

cli(identity=bad, good=False)
assert (root / "prior").read_bytes() == b"existing local data"
(t / "bad-payload").write_bytes((t / "payload").read_bytes()[:-10])
run(sys.executable, base / "pack.py", t / "bad-payload", t / "bad.pyz")
cli(app=t / "bad.pyz", good=False)
(root / "SingletonLock").symlink_to("examplehost-42")
cli(good=False)
(root / "SingletonLock").unlink()
assert list(root.iterdir()) == [root / "prior"]
installed = cli()
if gui:
    assert b"verify Profile 4 {'Normal': 'Kagi', 'Private': 'Brave'}" in installed
    assert b"verify Default {'Normal': 'DuckDuckGo'" in installed
    assert b"Default: set private search manually" in installed
backup = root.with_name(root.name + ".before-dolly-import")
assert (backup / "prior").read_bytes() == b"existing local data"
for i, d in enumerate(DIRECTORIES):
    p = root / d
    assert {"Preferences", "Bookmarks", "Finish setup.html"} <= {x.name for x in p.iterdir()}
    assert (
        json.loads((p / "Bookmarks").read_text())["roots"]["bookmark_bar"]["children"][0]["url"]
        == f"https://example.invalid/bookmark{i}"
    )
    assert (p / "Preferences").stat().st_mode & 0o077 == 0
    prefs = json.loads((p / "Preferences").read_bytes())
    trackers = prefs["profile"]["content_settings"]["exceptions"]["trackers"]
    assert trackers["*,*"]["setting"] == 2 and "https://AUTH-SECRET.invalid,*" not in trackers
    assert prefs["extensions"]["pinned_extensions"] == orders[i]
    assert prefs["brave"]["show_side_panel_button"] is bool(i)
    assert [(v["title"], v["url"]) for v in prefs["custom_links"]["list"]] == [
        (f"Fixture pin {i}", f"https://example.invalid/site{i}")
    ]
    assert ext in (p / "Finish setup.html").read_text()
state = json.loads((root / "Local State").read_text())
assert state["background_mode"]["enabled"] is False
assert state["brave"]["ad_block"]["custom_filters"] == "example.invalid##.synthetic"
assert state["profile"]["profiles_order"] == list(DIRECTORIES)
assert state["profile"]["last_used"] == "Profile 4"
assert [state["profile"]["info_cache"][d]["name"] for d in DIRECTORIES] == names
cli(good=False)
cli("rollback")
assert (root / "prior").read_bytes() == b"existing local data" and (
    backup / install.MARKER
).is_file()
cli("rollback")
print(
    "PASS privacy exclusions, per-profile export, bookmark/extension mapping, UID-only files, wrong key, truncated ciphertext, busy browser, preserve/rollback/idempotence."
)
cli("resume")
assert (root / install.MARKER).is_file() and (backup / "prior").is_file()
temporary.cleanup()
