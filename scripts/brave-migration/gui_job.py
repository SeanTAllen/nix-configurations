import contextlib
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import tempfile
import time
from pathlib import Path


def retry(get, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            result = get()
            if result:
                return result
        except (FileNotFoundError, subprocess.CalledProcessError, LookupError):
            pass
        time.sleep(0.12)
    raise RuntimeError("Brave settings session did not become ready")


def spawn(stack, args, env, output=subprocess.DEVNULL):
    proc = subprocess.Popen(
        args, env=env, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL
    )

    def cleanup():
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=6)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    stack.callback(cleanup)
    return proc


def check(args, env):
    return subprocess.check_output(
        args, text=True, env=env, timeout=8, stderr=subprocess.DEVNULL
    ).strip()


def display_env(stack, tmp):
    env = dict(
        os.environ,
        GDK_BACKEND="x11",
        ACCESSIBILITY_ENABLED="1",
        LANG="en_US.UTF-8",
        LANGUAGE="en_US:en",
        XAUTHORITY=str(tmp / "xauth"),
    )
    env.pop("WAYLAND_DISPLAY", None)
    for _ in range(30):
        num = 110 + secrets.randbelow(700)
        if not Path(f"/tmp/.X{num}-lock").exists() and not Path(f"/tmp/.X11-unix/X{num}").exists():
            break
    else:
        raise RuntimeError("No free private display")
    env["DISPLAY"] = f":{num}"
    (tmp / "xauth").touch(mode=0o600)
    subprocess.run(
        ["xauth", "-q"],
        input=f"add :{num} . {secrets.token_hex(16)}\n",
        env=env,
        text=True,
        check=True,
    )
    xvfb = spawn(
        stack,
        [
            "Xvfb",
            env["DISPLAY"],
            "-screen",
            "0",
            "1680x1050x24",
            "-nolisten",
            "tcp",
            "-auth",
            env["XAUTHORITY"],
        ],
        env,
    )
    retry(lambda: xvfb.poll() is None and check(["xdotool", "getdisplaygeometry"], env))
    daemon = spawn(
        stack, ["dbus-daemon", "--session", "--nofork", "--print-address=1"], env, subprocess.PIPE
    )
    bus = daemon.stdout.readline().decode().strip()
    if not bus.startswith("unix:"):
        raise RuntimeError("No private accessibility bus")
    private = dict(env, DBUS_SESSION_BUS_ADDRESS=bus)
    atspi = Path(env["DOLLY_ATSPI"])
    spawn(stack, [atspi / "at-spi-bus-launcher", "--launch-immediately"], private)
    busctl = ["busctl", "--address=" + bus]

    def enable():
        check(
            busctl
            + [
                "set-property",
                "org.a11y.Bus",
                "/org/a11y/bus",
                "org.a11y.Status",
                "IsEnabled",
                "b",
                "true",
            ],
            private,
        )
        return True

    retry(enable)
    reply = check(
        busctl + ["call", "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress"], private
    )
    addr = json.loads(reply.removeprefix("s "))
    if not addr.startswith("unix:"):
        raise RuntimeError("Unexpected accessibility transport")
    private["AT_SPI_BUS_ADDRESS"] = addr
    spawn(stack, [atspi / "at-spi2-registryd"], private)
    retry(
        lambda: "org.a11y.atspi.Registry" in check(["busctl", "--address=" + addr, "list"], private)
    )
    env["AT_SPI_BUS_ADDRESS"] = addr
    return env, private


def live_pid(root):
    host, pid = os.readlink(root / "SingletonLock").rsplit("-", 1)
    if host != socket.gethostname() or not pid.isdecimal():
        raise RuntimeError("Unexpected browser owner")
    args = (Path("/proc") / pid / "cmdline").read_bytes().split(b"\0")
    token = os.fsencode("--user-data-dir=" + str(root))
    if token not in args and not re.search(rb"(?:^| )" + re.escape(token) + rb"(?: |$)", args[0]):
        raise RuntimeError("Profile lock does not belong to the requested browser")
    return int(pid)


def run_profiles(root, request, journal, mode):
    with (
        tempfile.TemporaryDirectory(
            prefix="brave-settings-", dir=os.environ.get("XDG_RUNTIME_DIR")
        ) as tmp,
        contextlib.ExitStack() as stack,
    ):
        browser_env, access_env = display_env(stack, Path(tmp))
        private_config = Path(tmp) / "config"
        private_config.mkdir(mode=0o700)
        browser_env["XDG_CONFIG_HOME"] = str(private_config)
        for directory in request:
            if os.path.lexists(root / "SingletonLock"):
                owner, old_pid = os.readlink(root / "SingletonLock").rsplit("-", 1)
                if (
                    owner != socket.gethostname()
                    or not old_pid.isdecimal()
                    or Path("/proc", old_pid).exists()
                ):
                    raise RuntimeError("Close Brave fully before applying search settings")
            proc = subprocess.Popen(
                [
                    "brave",
                    "--user-data-dir=" + str(root),
                    "--profile-directory=" + directory,
                    "--ozone-platform=x11",
                    "--force-renderer-accessibility=complete",
                    "--lang=en-US",
                    "--window-size=1520,940",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--new-window",
                    "brave://settings/search",
                ],
                env=browser_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            pid = None
            try:
                pid = retry(lambda: live_pid(root))

                def get_window(pid=pid):
                    ids = check(
                        ["xdotool", "search", "--onlyvisible", "--pid", str(pid)], browser_env
                    ).splitlines()
                    titled = [(i, check(["xdotool", "getwindowname", i], browser_env)) for i in ids]
                    targets = [
                        i
                        for i, title in titled
                        if title.startswith(
                            ("Settings - Search engine", "New Tab -", "about:blank -")
                        )
                    ]
                    if len(targets) == 1:
                        return int(targets[0])
                    return int(ids[0]) if len(ids) == 1 else None

                window = retry(get_window, 30)
                args = [
                    os.path.realpath(os.sys.executable),
                    str(Path(__file__).resolve()),
                    "worker",
                    directory,
                    str(pid),
                    str(window),
                    str(journal),
                    mode,
                ]
                result = subprocess.run(
                    args,
                    check=False,
                    input=json.dumps(request[directory]),
                    text=True,
                    env=access_env,
                    timeout=150,
                )
                if result.returncode:
                    raise RuntimeError("Search update failed for " + directory)
                proc.wait(timeout=12)
            finally:
                if proc.poll() is None:
                    if pid is not None and Path("/proc", str(pid)).is_dir():
                        os.kill(pid, signal.SIGTERM)
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
            if os.path.lexists(root / "SingletonLock"):
                raise RuntimeError("Browser did not release profile after exit")


def worker(profile, pid, window, journal, mode):
    import sys

    import native_search

    request = json.load(sys.stdin)
    unavailable = json.loads(journal.read_text()) if journal.exists() else {}
    ui = native_search.SearchUI(pid, window)
    ui.open()
    try:
        confirmed = {}
        for label, desired in request.items():
            context = "Normal" if label == "Regular" else "Private"
            if label in unavailable.get(profile, []):
                continue
            current = ui.read()[context]
            if mode == "apply" and current != desired:
                try:
                    ui.set(context, current, desired)
                except native_search.ProviderUnavailable:
                    print(
                        f"{profile}: set {label.lower()} search manually (provider unavailable in this Brave).",
                        flush=True,
                    )
                    unavailable.setdefault(profile, []).append(label)
                    journal.write_text(json.dumps(unavailable))
                    continue
            if ui.read()[context] != desired:
                raise ValueError(f"{profile}: {label} search choice differs from the export")
            if desired == "Kagi":
                ui.manage()
                if ui.kagi_entry() is None:
                    raise ValueError("Expected public Kagi provider")
                ui.back()
            confirmed[context] = desired
        print(mode, profile, confirmed, flush=True)
    finally:
        ui.open()
        ui.exit()


if __name__ == "__main__":
    import sys

    if sys.argv[1] == "worker":
        worker(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), Path(sys.argv[5]), sys.argv[6])
    else:
        root = Path(sys.argv[1]).resolve()
        request = json.loads(Path(sys.argv[2]).read_bytes())
        run_profiles(root, request, Path(sys.argv[3]), sys.argv[4])
