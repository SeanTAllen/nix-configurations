import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

from Xlib import X, Xatom, Xutil, display


def send(sock, message):
    sock.sendall(json.dumps(message).encode() + b"\n")


class Meeting:
    def __init__(self, x, listener, logical_width):
        self.listener = listener
        self.x = x
        root = x.screen().root
        self.window = root.create_window(0, 0, 3840, 2160, 0, X.CopyFromParent)
        self.window.set_wm_class("zoom", "zoom")
        self.set_title(b"Zoom Meeting")
        self.resize(3840, 1250)
        self.window.map()
        root.change_property(x.intern_atom("_NET_ACTIVE_WINDOW"), Xatom.WINDOW, 32,
                             [self.window.id])
        x.sync()
        self.layout = {"window_size": [logical_width, 864]}
        self.focused = {"id": 2, "workspace_id": 1, "is_floating": False, "is_focused": True,
                        "app_id": "zoom", "title": "Zoom Meeting", "layout": self.layout}
        self.output = {"name": "eDP-1", "current_mode": 0,
                       "logical": {"width": 1536, "height": 864, "scale": 2.5, "transform": "Normal"}}

    def set_title(self, title):
        self.window.change_property(self.x.intern_atom("_NET_WM_NAME"),
                                    self.x.intern_atom("UTF8_STRING"), 8, title)

    def resize(self, width, minimum):
        self.window.set_wm_normal_hints(flags=Xutil.PMinSize, min_width=minimum, min_height=940)
        self.window.configure(width=width)

    @contextmanager
    def request(self, expected):
        try:
            peer, _ = self.listener.accept()
        except TimeoutError as exc:
            raise AssertionError(f"watcher did not request {expected}") from exc
        with peer:
            peer.settimeout(5)
            with peer.makefile("rb") as incoming:
                actual = json.loads(incoming.readline())
            assert actual == expected, (expected, actual)
            yield peer

    def observe(self, before_reply=None):
        # The watcher has finished the previous observation when it sends this request.
        # Change the X window here so each observation has a distinct input.
        with self.request("FocusedWindow") as peer:
            if before_reply:
                before_reply()
                self.x.sync()
            send(peer, {"Ok": {"FocusedWindow": self.focused}})
        with self.request("FocusedOutput") as peer:
            send(peer, {"Ok": {"FocusedOutput": self.output}})

    def expect_width(self, width):
        deadline = time.monotonic() + 5
        while (actual := self.window.get_geometry().width) != width:
            if time.monotonic() >= deadline:
                raise AssertionError(f"expected window width {width}, got {actual}")
            time.sleep(0.01)


@contextmanager
def session(watcher, logical_width):
    with ExitStack() as stack:
        directory = stack.enter_context(tempfile.TemporaryDirectory())
        path = str(Path(directory) / "niri.sock")
        listener = stack.enter_context(socket.socket(socket.AF_UNIX))
        listener.bind(path)
        listener.listen()
        listener.settimeout(5)
        x = display.Display()
        stack.callback(x.close)
        meeting = Meeting(x, listener, logical_width)
        child = stack.enter_context(subprocess.Popen(
            [sys.executable, watcher], env={**os.environ, "NIRI_SOCKET": path}))
        stack.callback(child.kill)
        with meeting.request("EventStream") as stream:
            send(stream, {"Ok": "Handled"})
            send(stream, {"WindowsChanged": {"windows": [meeting.focused]}})
            meeting.observe()
            yield meeting, stream


def check_layout_catches_up(watcher):
    with session(watcher, 1000) as (meeting, stream):
        meeting.layout["window_size"][0] = 1536
        send(stream, {"WindowLayoutsChanged": {"changes": [[meeting.focused["id"], meeting.layout]]}})
        meeting.observe()
        send(stream, {"WindowsChanged": {"windows": [meeting.focused]}})
        meeting.observe(lambda: meeting.window.configure(width=4943))

        def open_panel():
            assert meeting.window.get_geometry().width == 4943, "unchanged minimum caused a resize"
            meeting.resize(4943, 2353)

        meeting.observe(open_panel)
        meeting.expect_width(3840)
        meeting.observe()
        send(stream, {"WindowsChanged": {"windows": [meeting.focused]}})
        meeting.observe(lambda: meeting.resize(2738, 1250))
        meeting.expect_width(3840)


def check_minimum_changes_at_full_width(watcher):
    with session(watcher, 1536) as (meeting, stream):
        send(stream, {"WindowsChanged": {"windows": [meeting.focused]}})
        meeting.observe(lambda: meeting.resize(3840, 1300))
        meeting.observe(lambda: meeting.resize(4943, 2403))
        meeting.expect_width(3840)


def check_mismatched_titles(watcher):
    with session(watcher, 1536) as (meeting, stream):
        def open_other_meeting():
            meeting.set_title(b"Other Zoom Meeting")
            meeting.resize(4943, 2353)

        send(stream, {"WindowsChanged": {"windows": [meeting.focused]}})
        meeting.observe(open_other_meeting)
        meeting.observe()
        assert meeting.window.get_geometry().width == 4943, "watcher resized a different meeting"


if __name__ == "__main__":
    check_layout_catches_up(sys.argv[1])
    check_minimum_changes_at_full_width(sys.argv[1])
    check_mismatched_titles(sys.argv[1])
