import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time


PONY = "pony-dolly"
ANTI = "antithesis-dolly"
SERVICE = "incus-localhost.service"


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def wait(predicate, description):
    deadline = time.monotonic() + 10
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError(description)
        time.sleep(0.1)


def bindings(port):
    result = {}
    for table in ("tcp", "tcp6"):
        for line in Path("/proc/net", table).read_text().splitlines()[1:]:
            fields = line.split()
            address, number = fields[1].split(":")
            if int(number, 16) == port and fields[3] == "0A":
                result[address] = fields[9]
    return result


def published(port):
    wait(lambda: bindings(port).keys() == {"0100007F", "0" * 24 + "01000000"},
         f"expected both loopback listeners on {port}")


def withdrawn(port):
    wait(lambda: not bindings(port), f"port {port} still open")


def listener(address, port):
    sock = socket.socket(socket.AF_INET6 if ":" in address else socket.AF_INET)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((address, port))
    sock.listen()
    sock.settimeout(4)
    return sock


def guest_socket(name, address, port, uid=1000):
    state = json.loads(command("incus", "query", f"/1.0/instances/{name}/state"))
    proc = Path("/proc", str(state["pid"]))
    start, base, size = map(int, (proc / "uid_map").read_text().split())
    assert start == 0 and base > 0 and size > uid
    # A readiness probe would consume the one-shot callback.
    parent, child = socket.socketpair()
    pid = os.fork()
    if not pid:
        parent.close()
        os.setns(os.open(proc / "ns/net", os.O_RDONLY), os.CLONE_NEWNET)
        os.setgroups([])
        os.setgid(base + uid)
        os.setuid(base + uid)
        sock = listener(address, port)
        socket.send_fds(child, [b"x"], [sock.fileno()])
        os._exit(0)
    child.close()
    assert os.waitpid(pid, 0)[1] == 0
    with parent:
        _, fds, _, _ = socket.recv_fds(parent, 1, 1)
    sock = socket.socket(fileno=fds[0])
    # The proxy must inherit only its startup pipe, not the backend listener.
    sock.set_inheritable(False)
    sock.settimeout(4)
    return sock


def exchange(server, host="127.0.0.1", port=None):
    with socket.create_connection((host, port or server.getsockname()[1]), timeout=4) as client:
        client.sendall(b"ping")
        with server.accept()[0] as peer:
            peer.settimeout(4)
            assert peer.recv(4, socket.MSG_WAITALL) == b"ping"
            peer.sendall(b"pong")
        assert client.recv(4, socket.MSG_WAITALL) == b"pong"


def service_pid():
    return int(command("systemctl", "show", SERVICE, "-p", "MainPID", "--value"))


def callback():
    with guest_socket(PONY, "127.0.0.1", 1455) as server:
        published(1455)
        with socket.create_connection(("127.0.0.1", 1455), timeout=5) as client:
            with server.accept()[0] as peer:
                peer.settimeout(4)
                server.close()
                withdrawn(1455)
                pid = service_pid()
                worker, = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
                status = Path(f"/proc/{worker}/status").read_text().splitlines()
                fields = {line.split(":")[0]: line.split()[1:] for line in status}
                assert fields["Uid"] == fields["Gid"] == ["65534"] * 4
                assert not fields["Groups"] and int(fields["CapEff"][0], 16) == 0
                request = b"GET /auth/callback?code=dummy HTTP/1.0\r\n\r\n"
                client.sendall(request)
                client.shutdown(socket.SHUT_WR)
                assert peer.recv(len(request), socket.MSG_WAITALL) == request
                assert peer.recv(1) == b""
                time.sleep(1.1)
                peer.sendall(b"HTTP/1.0 200 OK\r\n\r\n")
            assert client.recv(100, socket.MSG_WAITALL) == b"HTTP/1.0 200 OK\r\n\r\n"
    assert "code=dummy" not in command("journalctl", "-u", SERVICE)


def collisions():
    with guest_socket(ANTI, "::1", 18001) as first:
        published(18001)
        with guest_socket(PONY, "0.0.0.0", 18001) as second:
            wait(lambda: "18001 already forwarded for antithesis-dolly" in
                 command("journalctl", "-u", SERVICE), "guest conflict")
            exchange(first)
            old = bindings(18001)
            first.close()
            wait(lambda: bindings(18001) != old, "first owner retained the port")
            published(18001)
            exchange(second, "::1")
    withdrawn(18001)

    for port, host in enumerate(("127.0.0.1", "::1"), 18002):
        with listener(host, port) as incumbent, guest_socket(PONY, "::", port) as guest:
            wait(lambda: f"{port} unavailable on Dolly" in
                 command("journalctl", "-u", SERVICE), "host conflict")
            assert len(bindings(port)) == 1
            exchange(incumbent, host)
            incumbent.close()
            published(port)
            exchange(guest)
            exchange(guest, "::1")
        withdrawn(port)


def competing_families():
    with guest_socket(PONY, "::1", 18006) as first:
        published(18006)
        with guest_socket(PONY, "127.0.0.1", 18006) as second:
            wait(lambda: "18006 has both families" in command("journalctl", "-u", SERVICE),
                 "address family conflict")
            exchange(first)
            old = bindings(18006)
            first.close()
            wait(lambda: bindings(18006) != old, "first family retained the port")
            published(18006)
            exchange(second, "::1")
    withdrawn(18006)


def docker_publish():
    state = json.loads(command("incus", "query", f"/1.0/instances/{PONY}/state"))
    proc = Path("/proc", str(state["pid"]))
    base = int((proc / "uid_map").read_text().split()[1])
    group = Path(f"/sys/fs/cgroup/lxc.payload.{PONY}/system.slice/docker.service")
    group.mkdir(parents=True)
    proxy = Path("/run/docker-proxy")
    shutil.copy(sys.argv[1], proxy)
    with guest_socket(PONY, "127.0.0.1", 18007, uid=0) as backend:
        reader, writer = os.pipe()
        pid = os.fork()
        if not pid:
            os.close(reader)
            (group / "cgroup.procs").write_text(str(os.getpid()))
            os.setns(os.open(proc / "ns/net", os.O_RDONLY), os.CLONE_NEWNET)
            os.setgroups([])
            os.setgid(base)
            os.setuid(base)
            # docker-proxy reports startup to dockerd on descriptor 3.
            os.dup2(writer, 3)
            os.execv(proxy, ["docker-proxy", "-proto", "tcp",
                                 "-host-ip", "0.0.0.0", "-host-port", "18008",
                                 "-container-ip", "127.0.0.1", "-container-port", "18007"])
        os.close(writer)
        try:
            with os.fdopen(reader) as startup:
                assert startup.readline().strip() == "0"
            published(18008)
            assert not bindings(18007)
            exchange(backend, port=18008)
            # An Arch upgrade can replace a binary while the proxy still runs.
            proxy.unlink()
            with guest_socket(ANTI, "127.0.0.1", 18008):
                wait(lambda: "18008 already forwarded for pony-dolly" in
                     command("journalctl", "-u", SERVICE), "lost running Docker proxy")
                exchange(backend, port=18008)
        finally:
            os.kill(pid, signal.SIGTERM)
            os.waitpid(pid, 0)
        withdrawn(18008)


def replacement():
    with guest_socket(PONY, "127.0.0.1", 0) as old:
        port = old.getsockname()[1]
        published(port)
        command("incus", "restart", "--force", PONY)
        withdrawn(port)
        with guest_socket(PONY, "127.0.0.1", port) as new:
            published(port)
            exchange(new)
    withdrawn(port)


def run():
    command("incus", "launch", "fixture", PONY)
    callback()
    command("incus", "launch", "fixture", ANTI)
    collisions()
    competing_families()
    docker_publish()
    replacement()
    with guest_socket(ANTI, "127.0.0.1", 18004) as old:
        published(18004)
        pid = service_pid()
        os.kill(pid, signal.SIGSTOP)
        wait(lambda: "State:\tT" in Path(f"/proc/{pid}/status").read_text(), "pause")
        old.close()
        with guest_socket(ANTI, "127.0.0.1", 18004, uid=0) as root:
            with socket.create_connection(("127.0.0.1", 18004), timeout=4) as client:
                client.sendall(b"excluded")
                os.kill(pid, signal.SIGCONT)
                withdrawn(18004)
                try:
                    assert client.recv(1) == b""
                except ConnectionResetError:
                    pass
                root.setblocking(False)
                try:
                    root.accept()
                except BlockingIOError:
                    pass
                else:
                    raise AssertionError("forwarded to a root listener")

    with guest_socket(ANTI, "127.0.0.1", 18005) as server:
        published(18005)
        with socket.create_connection(("::1", 18005), timeout=4) as client:
            with server.accept()[0]:
                command("systemctl", "stop", SERVICE)
                withdrawn(18005)
                assert client.recv(1) == b""


run()
