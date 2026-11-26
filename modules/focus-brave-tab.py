import json
import subprocess
import sys
import time


def read_json(*args):
    return json.loads(subprocess.check_output(args, timeout=3))


def windows(niri):
    return {w["id"]: w for w in read_json(niri, "msg", "-j", "windows")
            if w["app_id"] == "brave-browser"}


def unique_window(snapshot, title):
    matches = [w for w in snapshot.values() if w["title"] == title]
    return matches[0] if len(matches) == 1 else None


def tab_titles(tabctl, tab_id):
    tabs = read_json(tabctl, "list", "--browser", "Brave", "--format", "json")
    target = next((t for t in tabs if t["id"] == tab_id), None)
    if not target or not target["title"]:
        return None
    active = [t for t in tabs if t["windowId"] == target["windowId"] and t["active"]]
    if len(active) == 1 and active[0]["title"]:
        return (active[0]["title"] + " - Brave", target["title"] + " - Brave",
                target["active"])
    return None


def focus_target(tabctl, niri, tab_id):
    titles = tab_titles(tabctl, tab_id)
    if not titles:
        return None
    old_title, new_title, _ = titles
    before = windows(niri)
    old_window = unique_window(before, old_title)
    if old_window is None or any(w["title"] == new_title and w["id"] != old_window["id"]
                                 for w in before.values()):
        return None
    urgent_before = {w["id"] for w in before.values() if w["is_urgent"]}
    return old_window, new_title, urgent_before


def activate(tabctl, niri, tab_id):
    if not tab_id.startswith("brave."):
        subprocess.run([tabctl, "activate", "--focused", tab_id], check=True, timeout=5)
        return
    try:
        target = focus_target(tabctl, niri, tab_id)
    except (OSError, ValueError, subprocess.SubprocessError):
        target = None
    if target is None:
        subprocess.run([tabctl, "activate", tab_id], check=True, timeout=5)
        return

    old_window, new_title, urgent_before = target

    def competing_request(snapshot):
        return any(w["is_urgent"] and w["id"] != old_window["id"] and w["id"] not in urgent_before
                   for w in snapshot.values())

    subprocess.run([tabctl, "activate", "--focused", tab_id], check=True, timeout=5)
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        snapshot = windows(niri)
        if competing_request(snapshot):
            return
        candidate = unique_window(snapshot, new_title)
        if candidate and candidate["id"] == old_window["id"]:
            if candidate["is_focused"]:
                return
            if candidate["is_urgent"] and (not old_window["is_urgent"] or old_window["title"] != new_title):
                if tab_titles(tabctl, tab_id) != (new_title, new_title, True):
                    return
                snapshot = windows(niri)
                if competing_request(snapshot):
                    return
                current = unique_window(snapshot, new_title)
                if (current and current["id"] == candidate["id"]
                        and current["is_urgent"] and not current["is_focused"]):
                    subprocess.run([niri, "msg", "action", "focus-window", "--id",
                                    str(candidate["id"])], check=True, timeout=2)
                return
        time.sleep(0.05)


if __name__ == "__main__":
    activate(*sys.argv[1:])
