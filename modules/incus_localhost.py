import concurrent.futures
import contextlib
import http.client
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import time
from dataclasses import dataclass

GUESTS = ("pony-dolly", "antithesis-dolly")
SCAN_INTERVAL = 0.3
MAX_PORTS = 64
MAX_RELAYS = 64
IPV4 = "TCP4:127.0.0.1"
IPV6 = "TCP6:[::1]"


def instance_pid(name):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(2)
        sock.connect("/var/lib/incus/unix.socket")
        sock.sendall(
            f"GET /1.0/instances/{name}/state?project=default HTTP/1.1\r\n"
            "Host: localhost\r\nConnection: close\r\n\r\n".encode()
        )
        with http.client.HTTPResponse(sock) as response:
            response.begin()
            if response.status == 404:
                return None
            if response.status != 200:
                raise OSError(f"Incus returned HTTP {response.status}")
            return running_pid(json.load(response))


def running_pid(response):
    match response:
        case {"metadata": {"status": "Running", "pid": int(pid)}} if pid > 1:
            return pid
        case {"metadata": {"status": str(status)}} if status != "Running":
            return None
        case _:
            raise ValueError("invalid Incus instance state")


def host_uid(mapping, uid=1000):
    for row in mapping:
        guest, host, count = map(int, row.split())
        if guest <= uid < guest + count:
            return host + uid - guest
    raise ValueError(f"guest UID {uid} is unmapped")


def docker_sockets(name, namespace):
    # Both Arch images use docker.service. Read its proxy sockets without
    # waking a socket-activated daemon or connecting to a guest control API.
    group = Path(f"/sys/fs/cgroup/lxc.payload.{name}/system.slice/docker.service")
    try:
        pids = (group / "cgroup.procs").read_text().split()
    except FileNotFoundError:
        return set()
    sockets = set()
    for pid in pids:
        try:
            proc = os.open(f"/proc/{pid}", os.O_DIRECTORY)
        except (FileNotFoundError, ProcessLookupError):
            continue
        try:
            executable = os.path.basename(os.readlink("exe", dir_fd=proc))
            if executable.removesuffix(" (deleted)") != "docker-proxy":
                continue
            if not os.path.samestat(os.stat("ns/net", dir_fd=proc), os.fstat(namespace)):
                continue
            for fd in Path(f"/proc/self/fd/{proc}/fd").iterdir():
                with contextlib.suppress(FileNotFoundError, ProcessLookupError):
                    link = os.readlink(fd)
                    if link.startswith("socket:["):
                        sockets.add(link[8:-1])
        except (FileNotFoundError, ProcessLookupError):
            continue
        finally:
            os.close(proc)
    return sockets


def listeners(tables, uid, root, docker):
    # Linux prints each 32-bit word in native byte order. Dolly is x86_64.
    addresses = {
        "0100007F": IPV4,
        "00000000": IPV4,
        "0" * 24 + "01000000": IPV6,
        "0" * 32: IPV6,
    }
    targets = {}
    excluded = set()
    for table in tables:
        next(table)
        for row in table:
            fields = row.split()
            if fields[3] != "0A":
                continue
            address, raw_port = fields[1].split(":")
            port = int(raw_port, 16)
            if port < 1024:
                continue
            owner = int(fields[7])
            if owner != uid and not (owner == root and fields[9] in docker):
                excluded.add(port)
            elif address in addresses:
                targets.setdefault(port, set()).add(addresses[address])
    for port in excluded:
        targets.pop(port, None)
    return targets


@dataclass
class Guest:
    name: str
    proc: int
    namespace: int
    uid: int
    root: int

    @classmethod
    def discover(cls, name):
        pid = instance_pid(name)
        if not pid:
            return None
        # Pin both handles before confirming the PID. A reused PID must never
        # redirect an existing forward into another network namespace.
        with contextlib.ExitStack() as cleanup:
            proc = os.open(f"/proc/{pid}", os.O_DIRECTORY)
            cleanup.callback(os.close, proc)
            namespace = os.open("ns/net", os.O_RDONLY, dir_fd=proc)
            cleanup.callback(os.close, namespace)
            if os.path.samestat(os.fstat(namespace), os.stat("/proc/self/ns/net")):
                raise ValueError("container shares the host network")
            with open(f"/proc/self/fd/{proc}/uid_map") as mapping:
                rows = mapping.readlines()
                uid = host_uid(rows)
                root = host_uid(rows, 0)
            if instance_pid(name) != pid:
                return None
            cleanup.pop_all()
            return cls(name, proc, namespace, uid, root)

    def close(self):
        os.close(self.namespace)
        os.close(self.proc)

    def scan(self):
        if not os.path.samestat(os.stat("ns/net", dir_fd=self.proc), os.fstat(self.namespace)):
            raise OSError("network namespace changed")
        net = f"/proc/self/fd/{self.proc}/net"
        with open(f"{net}/tcp") as tcp, open(f"{net}/tcp6") as tcp6:
            docker = docker_sockets(self.name, self.namespace)
            return listeners((tcp, tcp6), self.uid, self.root, docker)


def bind_port(port):
    with contextlib.ExitStack() as cleanup:
        sockets = []
        for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
            sock = cleanup.enter_context(socket.socket(family))
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if family == socket.AF_INET6:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            sock.bind((host, port))
            sock.setblocking(False)
            sockets.append(sock)
        for sock in sockets:
            sock.listen()
        cleanup.pop_all()
        return sockets


@dataclass
class Forward:
    name: str
    guest: Guest
    target: str
    sockets: list
    limit_reported: bool = False

    def accept(self, sock, workers):
        try:
            conn, _ = sock.accept()
        except (BlockingIOError, ConnectionAbortedError):
            return
        with conn:
            port = sock.getsockname()[1]
            if len(workers) >= MAX_RELAYS:
                workers[:] = [worker for worker in workers if worker.poll() is None]
                if len(workers) >= MAX_RELAYS:
                    if not self.limit_reported:
                        print(f"{self.name} port {port} reached the relay limit ({MAX_RELAYS})")
                        self.limit_reported = True
                    return
            self.limit_reported = False
            try:
                if self.target in self.guest.scan().get(port, ()):
                    fd = self.guest.namespace
                    workers.append(subprocess.Popen([
                        "nsenter", f"--net=/proc/self/fd/{fd}",
                        "--setgid=65534", "--setuid=65534",
                        "socat", "-t60", "FD:0", f"{self.target}:{port},connect-timeout=5",
                    ], stdin=conn, pass_fds=(fd,)))
            except OSError as error:
                print(f"{self.name} port {port} failed: {error}")


def reconcile(forwards, guests, scans):
    conflicts = set()
    for port, forward in list(forwards.items()):
        current = scans.get(forward.name, {}).get(port, ())
        if forward.target not in current or guests.get(forward.name) is not forward.guest:
            for sock in forward.sockets:
                sock.close()
            del forwards[port]

    for name in GUESTS:
        for port, targets in sorted(scans.get(name, {}).items()):
            if port in forwards:
                owner = forwards[port].name
                if owner != name:
                    conflicts.add(f"{name} port {port} already forwarded for {owner}")
            elif len(forwards) >= MAX_PORTS:
                conflicts.add("localhost port limit reached")
            else:
                try:
                    target = IPV4 if IPV4 in targets else IPV6
                    forwards[port] = Forward(name, guests[name], target, bind_port(port))
                except OSError as error:
                    conflicts.add(f"{name} port {port} unavailable on Dolly: {error}")
            active = forwards.get(port)
            if active and active.name == name and len(targets) > 1:
                conflicts.add(f"{name} port {port} has both families, using {active.target}")
    return conflicts


def main():
    guests = {}
    pending = {}
    retry = {}
    forwards = {}
    workers = []
    previous = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(GUESTS)) as pool:
        while True:
            workers = [worker for worker in workers if worker.poll() is None]
            scans = {}
            for name in GUESTS:
                try:
                    if name in pending and pending[name].done():
                        guest = pending.pop(name).result()
                        if guest:
                            guests[name] = guest
                    if name in guests:
                        scans[name] = guests[name].scan()
                    elif name not in pending and time.monotonic() >= retry.get(name, 0):
                        pending[name] = pool.submit(Guest.discover, name)
                        retry[name] = time.monotonic() + 2
                except (OSError, ValueError, http.client.HTTPException) as error:
                    print(f"{name} unavailable: {error}")
                    if name in guests:
                        guests.pop(name).close()

            conflicts = reconcile(forwards, guests, scans)
            for message in sorted(conflicts - previous):
                print(message)
            previous = conflicts
            sockets = {sock: f for f in forwards.values() for sock in f.sockets}
            deadline = time.monotonic() + SCAN_INTERVAL
            while (wait := deadline - time.monotonic()) > 0:
                ready, _, _ = select.select(list(sockets), [], [], wait)
                for sock in ready:
                    sockets[sock].accept(sock, workers)


if __name__ == "__main__":
    main()
