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
    return old_window, new_title, urgent_before, len(before) == 1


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

    old_window, new_title, continuously_urgent, sole_window = target
    window_id = old_window["id"]

    def conflicting(snapshot):
        continuously_urgent.intersection_update(w["id"] for w in snapshot.values() if w["is_urgent"])
        return window_id not in snapshot or any(
            w["id"] != window_id and
            (w["title"] == new_title or (w["is_urgent"] and w["id"] not in continuously_urgent))
            for w in snapshot.values())

    def matches(window, sole, fresh_urgency):
        return window["title"] == new_title and (
            sole or old_window["title"] != new_title or fresh_urgency)

    subprocess.run([tabctl, "activate", "--focused", tab_id], check=True, timeout=5)
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        snapshot = windows(niri)
        if conflicting(snapshot):
            return
        sole_window = sole_window and len(snapshot) == 1
        candidate = snapshot[window_id]
        fresh_urgency = candidate["is_urgent"] and window_id not in continuously_urgent
        if matches(candidate, sole_window, fresh_urgency):
            if candidate["is_focused"]:
                return
            break
        time.sleep(0.05)
    else:
        return

    if tab_titles(tabctl, tab_id) != (new_title, new_title, True):
        return
    snapshot = windows(niri)
    if conflicting(snapshot):
        return
    current = snapshot[window_id]
    sole_window = sole_window and len(snapshot) == 1
    fresh_urgency = fresh_urgency and current["is_urgent"]
    if not current["is_focused"] and matches(current, sole_window, fresh_urgency):
        subprocess.run([niri, "msg", "action", "focus-window", "--id", str(window_id)],
                       check=True, timeout=2)


if __name__ == "__main__":
    activate(*sys.argv[1:])
