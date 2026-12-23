import itertools
import os
import socket
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, mock_open, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))
import incus_localhost as relay
sys.path.pop(0)


class DiscoveryTests(unittest.TestCase):
    def test_instance_state(self):
        self.assertEqual(relay.running_pid({"metadata": {"status": "Running", "pid": 42}}), 42)
        self.assertIsNone(relay.running_pid({"metadata": {"status": "Stopped"}}))
        for state in ({}, {"metadata": {"status": "Running"}},
                      {"metadata": {"status": "Running", "pid": None}}):
            with self.subTest(state=state), self.assertRaises(ValueError):
                relay.running_pid(state)

    def test_docker_service_membership_alone_does_not_qualify(self):
        with socket.socket() as sock, open("/proc/self/ns/net", "rb") as namespace:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            with patch.object(Path, "read_text", return_value=str(os.getpid())):
                self.assertFalse(relay.docker_sockets("pony-dolly", namespace.fileno()))

    def test_proxy_must_share_the_guest_network(self):
        readlink = os.readlink

        def as_proxy(path, **kwargs):
            if path == "exe":
                return "/usr/bin/docker-proxy"
            return readlink(path, **kwargs)

        with socket.socket() as sock, open("/proc/self/ns/mnt", "rb") as other:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            with patch.object(Path, "read_text", return_value=str(os.getpid())), \
                    patch.object(os, "readlink", side_effect=as_proxy):
                self.assertFalse(relay.docker_sockets("pony-dolly", other.fileno()))

    def test_discovery_discards_a_replaced_guest(self):
        pid = os.getpid()
        with patch.object(relay, "instance_pid", side_effect=[pid, pid + 1]), \
                patch.object(os.path, "samestat", return_value=False), \
                patch("builtins.open", mock_open(read_data="0 1000000 65536")), \
                patch.object(os, "close", wraps=os.close) as close:
            self.assertIsNone(relay.Guest.discover("pony-dolly"))
            handles = {call.args[0] for call in close.call_args_list}
            self.assertEqual(len(handles), 2)
            for handle in handles:
                with self.assertRaises(OSError):
                    os.fstat(handle)

    def test_uid_range_boundaries(self):
        self.assertEqual(relay.host_uid(["0 1000000 1001"]), 1001000)
        self.assertEqual(relay.host_uid(["0 1000000 1000", "1000 42 1"]), 42)
        with self.assertRaises(ValueError):
            relay.host_uid(["0 1000000 1000", "1001 42 10"])

    def test_never_forward_the_host(self):
        with patch.object(relay, "instance_pid", return_value=os.getpid()):
            with self.assertRaisesRegex(ValueError, "host network"):
                relay.Guest.discover("pony-dolly")

    def test_listener_selection(self):
        def row(address, port, uid=1001000, state="0A", inode=42):
            return f"0: {address}:{port:04X} remote {state} queue timer retries {uid} 0 {inode}"

        v4 = [
            "header",
            row("0100007F", 1023), row("0100007F", 1024),
            row("0100007F", 1455, state="01"), row("0100007F", 8000, uid=1000000),
            row("00000000", 8080, uid=1000000, inode=99),
            row("00000000", 8081, uid=1000100, inode=98),
            row("0A64000A", 8001), row("00000000", 8002),
            row("0100007F", 8002, uid=1000000), row("00000000", 8003),
        ]
        v6 = ["header", row("0" * 32, 8003), row("0" * 24 + "01000000", 65535)]
        self.assertEqual(relay.listeners((iter(v4), iter(v6)), 1001000, 1000000, {"98", "99"}), {
            1024: {"TCP4:127.0.0.1"}, 8003: {"TCP4:127.0.0.1", "TCP6:[::1]"},
            8080: {"TCP4:127.0.0.1"}, 65535: {"TCP6:[::1]"},
        })


class OwnershipTests(unittest.TestCase):
    def test_owner_does_not_depend_on_discovery_order(self):
        guests = {name: object() for name in relay.GUESTS}
        for order in itertools.permutations(guests):
            for incumbent in (None, *order):
                with self.subTest(order=order, incumbent=incumbent):
                    scans = {name: {1455: {"TCP4:127.0.0.1"}} for name in order}
                    forwards = {}
                    with patch.object(relay, "bind_port", return_value=[]):
                        if incumbent:
                            relay.reconcile(forwards, guests, {incumbent: scans[incumbent]})
                        conflicts = relay.reconcile(forwards, guests, scans)
                        self.assertEqual(forwards[1455].name, incumbent or "pony-dolly")
                        self.assertEqual(len(conflicts), 1)
                        self.assertEqual(relay.reconcile(forwards, guests, {}), set())
                        self.assertEqual(forwards, {})

    def test_limit_recovers_after_withdrawal(self):
        with patch.object(relay, "MAX_PORTS", 1), patch.object(relay, "bind_port", return_value=[]):
            guests = {"pony-dolly": object()}
            scans = {"pony-dolly": {4000: {"TCP4:127.0.0.1"}, 4001: {"TCP4:127.0.0.1"}}}
            forwards = {}
            self.assertTrue(relay.reconcile(forwards, guests, scans))
            self.assertEqual(list(forwards), [4000])
            del scans["pony-dolly"][4000]
            self.assertFalse(relay.reconcile(forwards, guests, scans))
            self.assertEqual(list(forwards), [4001])

    def test_family_ownership(self):
        guests = {"pony-dolly": object()}
        for first, second in itertools.permutations(("TCP4:127.0.0.1", "TCP6:[::1]")):
            with self.subTest(first=first), patch.object(relay, "bind_port", return_value=[]):
                forwards = {}

                def update(*targets):
                    ports = {1455: set(targets)} if targets else {}
                    return relay.reconcile(forwards, guests, {"pony-dolly": ports})

                self.assertFalse(update(first))
                self.assertTrue(update(first, second))
                self.assertEqual(forwards[1455].target, first)
                self.assertFalse(update(second))
                self.assertEqual(forwards[1455].target, second)
                self.assertFalse(update())
                self.assertTrue(update(first, second))
                self.assertEqual(forwards[1455].target, "TCP4:127.0.0.1")


class RelayTests(unittest.TestCase):
    def test_capacity_and_recheck(self):
        with socket.socket() as listener, patch.object(relay, "MAX_RELAYS", 1):
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            guest = Mock()
            guest.scan.return_value = {port: {"TCP4:127.0.0.1"}}
            forward = relay.Forward("pony-dolly", guest, "TCP4:127.0.0.1", [listener])
            workers = []

            def connect():
                with socket.create_connection(listener.getsockname(), timeout=2):
                    forward.accept(listener, workers)

            with patch.object(relay.subprocess, "Popen") as spawn:
                connect()
                spawn.assert_called_once()
                spawn.return_value.poll.return_value = None
                with patch("builtins.print") as report:
                    connect()
                    connect()
                    report.assert_called_once_with(f"pony-dolly port {port} reached the relay limit (1)")
                spawn.assert_called_once()
                spawn.return_value.poll.return_value = 0
                connect()
                self.assertEqual(spawn.call_count, 2)
                self.assertEqual(len(workers), 1)
                guest.scan.return_value = {}
                connect()
                self.assertEqual(spawn.call_count, 2)
                self.assertEqual(workers, [])
