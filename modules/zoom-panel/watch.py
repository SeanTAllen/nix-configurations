import json
import os
import select
import socket
import sys
import time

from Xlib import X, Xatom, Xutil, display, error

from zoom_panel_state import PanelCycle


def connect():
    sock = socket.socket(socket.AF_UNIX)
    sock.connect(os.environ["NIRI_SOCKET"])
    return sock


def query(request):
    with connect() as sock, sock.makefile("rb") as reply:
        sock.sendall(json.dumps(request).encode() + b"\n")
        return json.loads(reply.readline())["Ok"][request]


def meeting(window):
    return (window and window["app_id"] == "zoom" and not window["is_floating"]
            and "meeting" in (window["title"] or "").lower())


class Watcher:
    def __init__(self):
        self.x = None
        self.window = None
        self.context = None
        self.cycle = None

    def reset(self):
        if self.x:
            self.x.close()
        self.__init__()

    def observe(self):
        focused = query("FocusedWindow")
        if not meeting(focused):
            self.reset()
            return
        output = query("FocusedOutput")
        logical = (output or {}).get("logical")
        if (not logical or output["name"] != "eDP-1" or logical["scale"] != 2.5
                or logical["transform"] != "Normal"):
            self.reset()
            return

        if self.x is None:
            self.x = display.Display()
            self.root = self.x.screen().root
            self.active = self.x.intern_atom("_NET_ACTIVE_WINDOW")
            self.name = self.x.intern_atom("_NET_WM_NAME")
            self.root.change_attributes(event_mask=X.PropertyChangeMask)

        active = self.root.get_full_property(self.active, Xatom.WINDOW)
        xid = active.value[0] if active and len(active.value) == 1 else 0
        if not xid:
            self.window = self.context = self.cycle = None
            return
        window = self.x.create_resource_object("window", xid)
        context = (focused["id"], focused["workspace_id"], xid, logical, output["current_mode"])
        if self.context != context:
            self.cycle = None
            self.window = window
            self.context = context
            window.change_attributes(event_mask=X.StructureNotifyMask | X.PropertyChangeMask,
                                     onerror=error.CatchError(error.BadWindow))
        title = window.get_full_property(self.name, X.AnyPropertyType)
        wm_class = window.get_wm_class()
        if (not wm_class or "zoom" not in [s.lower() for s in wm_class] or not title
                or bytes(title.value).decode("utf-8", "replace") != focused["title"]):
            self.cycle = None
            return
        hints = window.get_wm_normal_hints()
        if hints is None or not hints.flags & Xutil.PMinSize:
            self.cycle = None
            return
        geometry = window.get_geometry()
        width, height = geometry.width, geometry.height
        if self.cycle and self.cycle.observe(width, height, hints.min_width, time.monotonic()):
            window.configure(width=self.cycle.width, onerror=error.CatchError(error.BadWindow))
            self.x.sync()
        if self.cycle is None or not self.cycle.valid:
            if (focused["layout"]["window_size"][0] == logical["width"]
                    and width == round(logical["width"] * logical["scale"])):
                self.cycle = PanelCycle(width, height, hints.min_width)

    def update(self):
        try:
            self.observe()
        except error.BadWindow:
            self.window = self.context = self.cycle = None

    def x_events(self):
        changed = False
        while self.x.pending_events():
            event = self.x.next_event()
            if event.type == X.PropertyNotify and event.atom == self.active:
                self.cycle = None
                changed = True
            elif self.window and getattr(event, "window", None) == self.window:
                if (event.type in (X.ConfigureNotify, X.DestroyNotify)
                        or event.type == X.PropertyNotify and event.atom == Xatom.WM_NORMAL_HINTS):
                    changed = True
        if changed:
            self.update()

    def niri_event(self, event):
        if "WindowFocusChanged" in event and self.context:
            if event["WindowFocusChanged"]["id"] != self.context[0]:
                self.reset()
        if "WindowClosed" in event and self.context and event["WindowClosed"]["id"] == self.context[0]:
            self.reset()
        change = event.get("WindowOpenedOrChanged", {}).get("window", {})
        layouts = event.get("WindowLayoutsChanged", {}).get("changes", [])
        tracked_layout = self.context and any(wid == self.context[0] for wid, _ in layouts)
        if ("WindowsChanged" in event or "WindowFocusChanged" in event or tracked_layout
                or change.get("is_focused") or self.context and "WorkspacesChanged" in event):
            self.update()


def main():
    watcher = Watcher()
    with connect() as events:
        events.sendall(b'"EventStream"\n')
        buffer = b""
        while True:
            while watcher.x and watcher.x.pending_events():
                watcher.x_events()
            streams = [events, watcher.x] if watcher.x else [events]
            ready, _, _ = select.select(streams, [], [])
            if events in ready:
                incoming = events.recv(65536)
                if not incoming:
                    sys.exit("niri event stream closed")
                buffer += incoming
                while b"\n" in buffer:
                    message, buffer = buffer.split(b"\n", 1)
                    watcher.niri_event(json.loads(message))
            if watcher.x and watcher.x in ready:
                watcher.x_events()


if __name__ == "__main__":
    main()
