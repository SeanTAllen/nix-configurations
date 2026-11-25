import fcntl
import ipaddress
import socket
import subprocess
import sys

import gi

gi.require_version("NM", "1.0")
from gi.repository import Gio, GLib, NM


def home_rules(excluded_iface):
    client = NM.Client.new(None)
    for device in client.get_devices():
        connection = device.get_active_connection()
        if not connection or connection.get_state() != NM.ActiveConnectionState.ACTIVATED:
            continue
        if device.get_state() != NM.DeviceState.ACTIVATED:
            continue
        if connection.get_id() != "253" or connection.get_connection_type() not in (
            "802-3-ethernet", "802-11-wireless"
        ):
            continue
        iface = device.get_ip_iface()
        if not iface or iface == excluded_iface:
            continue
        index = socket.if_nametoindex(iface)
        for family, config in (("ip", device.get_ip4_config()), ("ip6", device.get_ip6_config())):
            if not config:
                continue
            routes = sorted(config.get_routes(), key=lambda route: (-route.get_prefix(), route.get_metric()))
            for route in routes:
                if not route.get_prefix():
                    continue
                subnet = ipaddress.ip_network((route.get_dest(), route.get_prefix()), strict=False)
                kind = route.get_attribute("type")
                direct = not route.get_next_hop() and (kind is None or kind.unpack() == "unicast")
                verdict = "accept" if direct else "drop"
                yield f"add rule inet dolly_ssh home meta iif {index} {family} saddr {subnet} {verdict}"


def update(excluded_iface=None, *, clear=False, dispatched=False):
    with open("/run/dolly-home-ssh.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rules = ["flush chain inet dolly_ssh home"]
        try:
            if dispatched:
                status = subprocess.run(["systemctl", "is-active", "--quiet", "home-ssh-lan.service"])
                clear = status.returncode != 0
            if not clear:
                rules.extend(home_rules(excluded_iface))
            subprocess.run(["nft", "-f", "-"], input="\n".join(rules) + "\n", text=True, check=True)
        except Exception:
            subprocess.run(["nft", "flush", "chain", "inet", "dolly_ssh", "home"], check=True)
            raise


# IPv6 router advertisements can change on-link prefixes while the same
# NetworkManager profile stays active.
def watch_network():
    loop = GLib.MainLoop()
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
    pending = False

    def refresh():
        nonlocal pending
        pending = False
        try:
            update()
        except Exception:
            loop.quit()
            raise
        return GLib.SOURCE_REMOVE

    def changed(*_):
        nonlocal pending
        if not pending:
            pending = True
            GLib.idle_add(refresh)

    for interface in ("IP4Config", "IP6Config", "Connection.Active"):
        bus.signal_subscribe(
            "org.freedesktop.NetworkManager", "org.freedesktop.DBus.Properties",
            "PropertiesChanged", None, f"org.freedesktop.NetworkManager.{interface}",
            Gio.DBusSignalFlags.NONE, changed,
        )
    update()
    loop.run()
    raise SystemExit(1)


if __name__ == "__main__":
    match sys.argv[1:]:
        case []:
            update()
        case ["--watch"]:
            watch_network()
        case ["--clear"]:
            update(clear=True)
        case ["--dispatch"]:
            update(dispatched=True)
        case ["--dispatch", iface]:
            update(excluded_iface=iface, dispatched=True)
        case _:
            raise SystemExit("expected --watch, --clear, --dispatch [IFACE], or no arguments")
