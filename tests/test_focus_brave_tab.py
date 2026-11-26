import importlib.util
import pathlib
import subprocess
import unittest
from unittest import mock


path = pathlib.Path(__file__).resolve().parents[1] / "modules" / "focus-brave-tab.py"
spec = importlib.util.spec_from_file_location("focus_brave_tab", path)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)

tab_id = "brave.52.71"


def window(window_id, title, *, urgent=False, app="brave-browser"):
    return {"id": window_id, "app_id": app, "title": title + " - Brave",
            "is_urgent": urgent, "is_focused": False}


def tabs(selected):
    return [{"id": tab_id, "title": "Selected", "active": selected, "windowId": 52},
            {"id": "brave.52.70", "title": "Previous", "active": not selected, "windowId": 52}]


class TabFocusTest(unittest.TestCase):
    def exercise(self, snapshots, *, selected=False, fail_activation=False, post_tabs=None):
        tab_lists = iter([tabs(selected), tabs(True) if post_tabs is None else post_tabs])
        frames = iter(snapshots)

        def read(*args):
            frame = next(tab_lists) if args[0] == "tabctl" else next(frames)
            if isinstance(frame, Exception):
                raise frame
            return frame

        actions = []
        def record(args, **kwargs):
            actions.append(args)
            if fail_activation:
                raise subprocess.CalledProcessError(1, args)

        with (mock.patch.object(helper, "read_json", side_effect=read),
              mock.patch.object(helper.subprocess, "run", side_effect=record),
              mock.patch.object(helper.time, "sleep"),
              mock.patch.object(helper.time, "monotonic", side_effect=[0, 0.1, 0.2, 1.1])):
            if fail_activation:
                with self.assertRaises(subprocess.CalledProcessError):
                    helper.activate("tabctl", "niri", tab_id)
            else:
                helper.activate("tabctl", "niri", tab_id)
        return actions

    def test_delayed_title_then_focus_the_compositor_id(self):
        before = [window(52, "Other"), window(8, "Previous")]
        after = [window(52, "Other"), window(8, "Selected", urgent=True),
                 window(3, "Selected", urgent=True, app="other")]
        resized = [dict(w, layout={"window_size": [502, 750]}) for w in after]
        self.assertEqual(self.exercise([before, before, after, resized]), [
            ["tabctl", "activate", "--focused", tab_id],
            ["niri", "msg", "action", "focus-window", "--id", "8"]])

    def test_conflicting_titles_only_select_the_tab(self):
        for title in ("Previous", "Selected"):
            for reverse in (False, True):
                before = [window(8, "Previous"), window(52, title, urgent=True)]
                with self.subTest(title=title, reverse=reverse):
                    self.assertEqual(self.exercise([before[::-1] if reverse else before]),
                                     [["tabctl", "activate", tab_id]])

    def test_urgency_must_identify_the_selected_window(self):
        before = [window(8, "Previous"), window(52, "Other")]
        for after in ([window(8, "Previous"), window(52, "Selected", urgent=True)],
                      [window(8, "Selected", urgent=True), window(52, "Selected", urgent=True)],
                      [window(8, "Selected"), window(52, "Other", urgent=True)], []):
            with self.subTest(after=after):
                self.assertEqual(self.exercise([before, after, after]),
                                 [["tabctl", "activate", "--focused", tab_id]])

    def test_already_active_tab_requires_fresh_urgency(self):
        after = [window(8, "Selected", urgent=True)]
        self.assertEqual(self.exercise([after, after, after], selected=True),
                         [["tabctl", "activate", "--focused", tab_id]])
        self.assertEqual(self.exercise([[window(8, "Selected")], after, after], selected=True),
                         [["tabctl", "activate", "--focused", tab_id],
                          ["niri", "msg", "action", "focus-window", "--id", "8"]])

    def test_second_window_requests_focus_during_selection(self):
        before = [window(8, "Selected"), window(9, "Loading")]
        acknowledged = [window(8, "Selected", urgent=True), window(9, "Loading")]
        conflict = [window(8, "Selected", urgent=True), window(9, "Loading", urgent=True)]
        for snapshots in ([before, conflict], [before, acknowledged, conflict]):
            with self.subTest(snapshots=snapshots):
                self.assertEqual(self.exercise(snapshots, selected=True),
                                 [["tabctl", "activate", "--focused", tab_id]])

    def test_late_duplicate_stops_focus(self):
        before = [window(8, "Previous"), window(52, "Other")]
        after = [window(8, "Selected", urgent=True), window(52, "Other")]
        duplicate = [window(8, "Selected", urgent=True), window(52, "Selected")]
        self.assertEqual(self.exercise([before, after, duplicate]),
                         [["tabctl", "activate", "--focused", tab_id]])

    def test_unavailable_compositor_still_selects_the_tab(self):
        timeout = subprocess.TimeoutExpired(["niri", "msg"], 3)
        self.assertEqual(self.exercise([timeout]), [["tabctl", "activate", tab_id]])

    def test_target_disappears_or_activation_fails(self):
        before = [window(8, "Previous")]
        after = [window(8, "Selected", urgent=True)]
        self.assertEqual(self.exercise([before, after], post_tabs=[]),
                         [["tabctl", "activate", "--focused", tab_id]])
        self.assertEqual(self.exercise([before], fail_activation=True),
                         [["tabctl", "activate", "--focused", tab_id]])
