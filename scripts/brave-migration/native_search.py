import subprocess
import time

import pyatspi as ax

SEARCH = "Settings - Search engine"
MANAGE = "Settings - Manage search engines and site search"
KAGI_FIELDS = {
    "Name": "Kagi",
    "Shortcut": "kagi.com",
    "URL with %s in place of query": "https://kagi.com/search?q=%s",
}


def descendants(root):
    stack = [root]
    while stack:
        node = stack.pop()
        if node is not None:
            yield node
            stack.extend(reversed(list(node)))


def one(nodes):
    values = list(nodes)
    if len(values) != 1:
        raise LookupError(f"Expected one matching control, found {len(values)}")
    return values[0]


def matching(root, role, name=None):
    return (
        n for n in descendants(root) if n.getRoleName() == role and (name is None or n.name == name)
    )


def wait(fn):
    deadline = time.monotonic() + 8
    while True:
        try:
            value = fn()
            if value:
                return value
        except (LookupError, RuntimeError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError("Expected Brave Settings control or state did not appear")
        time.sleep(0.1)


def activate(node):
    action = node.queryAction()
    names = ("press", "click", "select", "jump", "clickAncestor", "open")
    index = one(i for i in range(action.nActions) if action.getName(i) in names)
    if not action.doAction(index):
        raise RuntimeError("Could not activate control")


class ProviderUnavailable(ValueError):
    pass


class SearchUI:
    def __init__(self, pid, window_id):
        self.pid = pid
        self.window_id = str(window_id)
        if int(self.x("getwindowpid", self.window_id)) != pid:
            raise ValueError("Window does not belong to the specified process")
        self.app = wait(
            lambda: one(
                n
                for n in ax.Registry.getDesktop(0)
                if n.get_process_id() == pid and n.name == "Brave Browser"
            )
        )

    def x(self, *args):
        return subprocess.check_output(["xdotool", *args], text=True).strip()

    def focus(self):
        self.x("windowfocus", "--sync", self.window_id)
        if int(self.x("getwindowfocus")) != int(self.window_id):
            raise RuntimeError("Window lost focus")

    def open(self):
        window_title = self.x("getwindowname", self.window_id)
        if not window_title.startswith(SEARCH + " - "):
            self.navigate_to_search()
        wait(lambda: self.document(SEARCH))

    def navigate_to_search(self):
        def address_bar():
            frame = self.window_frame(self.x("getwindowname", self.window_id))
            return one(
                n
                for bar in matching(frame, "tool bar")
                for n in matching(bar, "entry", "Address and search bar")
            )

        entry = wait(address_bar)
        self.focus()
        if not entry.queryComponent().grabFocus():
            raise RuntimeError("Cannot focus the Brave address bar")
        wait(lambda entry=entry: entry.getState().contains(ax.STATE_FOCUSED))
        self.x("key", "--clearmodifiers", "ctrl+a")
        self.x("type", "--clearmodifiers", "brave://settings/search")
        wait(
            lambda entry=entry: (
                entry.getState().contains(ax.STATE_FOCUSED)
                and entry.queryText().getText(0, -1) == "brave://settings/search"
            )
        )
        self.x("key", "--clearmodifiers", "Return")

    def window_frame(self, window_title):
        if not window_title:
            raise LookupError("The target window does not have a title yet")
        return one(
            n
            for n in self.app
            if n.getRoleName() == "frame"
            and (n.name == window_title or n.name.startswith(window_title + " - "))
        )

    def frame(self, title):
        window_title = self.x("getwindowname", self.window_id)
        if not (window_title.startswith(title + " - ") and window_title.endswith("Brave")):
            raise LookupError("Specified window is not on the expected Brave Settings page")
        return self.window_frame(window_title)

    def document(self, title):
        return one(matching(self.frame(title), "document web", title))

    def controls(self, context):
        doc = wait(lambda: self.document(SEARCH))
        label = one(matching(doc, "static", context + " Window"))
        siblings = list(label.parent)
        start = label.getIndexInParent()
        description, value, button = siblings[start + 1 : start + 4]
        expected = {
            "Normal": "Search engine used in the address bar.",
            "Private": "Search engine used in the address bar for private windows.",
        }
        if (
            one(n for n in description if n.getRoleName() == "static").name.strip()
            != expected[context]
        ):
            raise LookupError("Unexpected context description")
        return one(matching(value, "static")).name, one(matching(button, "button", "Change"))

    def read(self):
        return {
            context: value
            for context in ("Normal", "Private")
            for value, _ in [wait(lambda context=context: self.controls(context))]
        }

    def manage(self):
        activate(
            one(matching(self.document(SEARCH), "link", "Manage search engines and site search"))
        )
        doc = wait(lambda: self.document(MANAGE))
        wait(lambda: any(cell.name.endswith(" (Default)") for cell in matching(doc, "table cell")))
        return doc

    def back(self):
        activate(one(matching(self.document(MANAGE), "menu item", "Search engine")))
        wait(lambda: self.document(SEARCH))

    def kagi_entry(self):
        doc = self.document(MANAGE)
        names = {
            cell.name
            for cell in matching(doc, "table cell")
            if cell.name in ("Kagi", "Kagi (Default)")
        }
        if not names:
            if list(matching(doc, "table cell", "kagi.com")):
                raise ValueError("Kagi shortcut already belongs to another site search")
            return None
        name = one(names)
        row = one(matching(doc, "table cell", name)).parent
        one(matching(row, "table cell", "kagi.com"))
        activate(one(matching(row, "button", "Click to open Edit dialog for " + name)))
        dialog = wait(
            lambda: one(
                n
                for n in matching(self.frame(MANAGE), "dialog")
                if n.name in ("Edit search engine", "Edit site search")
            )
        )
        try:
            for label, expected in KAGI_FIELDS.items():
                entry = one(matching(dialog, "entry", label))
                if entry.queryText().getText(0, -1) != expected:
                    raise ValueError("Existing Kagi entry differs from the public provider")
        finally:
            activate(one(matching(dialog, "button", "Cancel")))
        return name

    def add_kagi(self):
        activate(one(matching(self.document(MANAGE), "button", "Add")))
        dialog = wait(lambda: one(matching(self.frame(MANAGE), "dialog", "Add site search")))
        for label, value in KAGI_FIELDS.items():
            entry = one(matching(dialog, "entry", label))
            self.focus()
            if not entry.queryComponent().grabFocus():
                raise RuntimeError("Cannot focus provider field")
            wait(lambda entry=entry: entry.getState().contains(ax.STATE_FOCUSED))
            self.x("type", "--clearmodifiers", value)
            wait(lambda entry=entry, value=value: entry.queryText().getText(0, -1) == value)
        activate(one(matching(dialog, "button", "Add")))
        wait(lambda: one(matching(self.document(MANAGE), "table cell", "Kagi")))

    def set_kagi(self):
        self.manage()
        name = self.kagi_entry()
        if name is None:
            self.add_kagi()
            name = self.kagi_entry()
        if name == "Kagi":
            activate(one(matching(self.document(MANAGE), "button", "More actions for Kagi")))
            item = wait(lambda: one(matching(self.frame(MANAGE), "menu item", "Make default")))
            activate(item)
            wait(lambda: one(matching(self.document(MANAGE), "table cell", "Kagi (Default)")))
        self.back()

    def exit(self):
        frame = self.frame(SEARCH)
        menu = one(
            n
            for n in matching(frame, "button", "Brave")
            if n.description == "Customize and control Brave"
        )
        activate(menu)
        item = wait(lambda: one(matching(self.frame(SEARCH), "menu item", "Exit")))
        activate(item)

    def set(self, context, expected, desired):
        current, button = self.controls(context)
        if current != expected:
            raise ValueError("Current search provider differs from expected")
        if desired == "Kagi":
            if context != "Normal":
                raise ValueError("Custom Kagi is supported only for normal windows")
            self.set_kagi()
        elif desired != current:
            activate(button)
            frame = self.frame(SEARCH)
            dialog = wait(lambda: one(matching(frame, "dialog")))
            if ("Private Windows" in dialog.name) != (context == "Private"):
                raise ValueError("Unexpected search context in dialog")
            choices = list(matching(dialog, "static", desired))
            if not choices:
                cancel = one(matching(dialog, "button", "Cancel"))
                activate(cancel)
                raise ProviderUnavailable(desired)
            name = one(choices)
            activate(name)
            radio = one(matching(name.parent.parent, "radio button"))
            wait(lambda: radio.getState().contains(ax.STATE_CHECKED))
            activate(one(matching(dialog, "button", "Set as default")))
        wait(lambda: self.controls(context)[0] == desired)
