from contextlib import closing
import subprocess
import time
from pathlib import Path

from evdev import InputDevice, UInput, ecodes as e, list_devices


def await_wheel():
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        for path in list_devices():
            wheel = InputDevice(path)
            if wheel.name == "TrackPoint scroll wheel" and e.BTN_LEFT in wheel.active_keys():
                return wheel
            wheel.close()
        time.sleep(0.05)
    raise RuntimeError("TrackPoint never delivered wheel events")


def check_frame(stick, wheel, inputs, expected):
    for event in inputs:
        stick.write(*event)
    stick.syn()
    frame = []
    for event in wheel.read_loop():
        if event.type == e.EV_SYN:
            break
        frame.append((event.type, event.code, event.value))
    assert sorted(frame) == sorted(expected), (frame, expected)


def properties(device):
    subprocess.run(["udevadm", "settle"], check=True)
    return subprocess.check_output(["udevadm", "info", "-q", "property", "-n", device.path], text=True).splitlines()


buttons = [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE]
with UInput({e.EV_KEY: buttons, e.EV_REL: [e.REL_X, e.REL_Y]}, name="Test external stick",
            input_props=[e.INPUT_PROP_POINTING_STICK], bustype=e.BUS_USB) as external:
    props = properties(external.device)
    assert "ID_INPUT_POINTINGSTICK=1" in props
    assert "LIBINPUT_IGNORE_DEVICE=1" not in props
    assert not any("trackpoint-scroll@" in prop for prop in props)
    check_frame(external, external.device, [(e.EV_REL, e.REL_X, 7)], [(e.EV_REL, e.REL_X, 7)])

with UInput({e.EV_KEY: buttons, e.EV_REL: [e.REL_X, e.REL_Y]}, name="Test built-in stick",
            input_props=[e.INPUT_PROP_POINTING_STICK], bustype=e.BUS_I8042) as stick:
    stick.write(e.EV_KEY, e.BTN_LEFT, 1)
    stick.syn()
    unit = f"trackpoint-scroll@{Path(stick.device.path).name}.service"
    assert "LIBINPUT_IGNORE_DEVICE=1" in properties(stick.device)
    with closing(await_wheel()) as wheel:
        assert e.BTN_LEFT in wheel.active_keys()
        release = (e.EV_KEY, e.BTN_LEFT, 0)
        stick.write(*release)
        stick.syn()
        released = False
        for event in wheel.read_loop():
            if (event.type, event.code, event.value) == release:
                released = True
            if released and event.type == e.EV_SYN:
                break
        props = properties(wheel)
        assert "ID_INPUT_MOUSE=1" in props
        assert "LIBINPUT_IGNORE_DEVICE=1" not in props
        check_frame(stick, wheel, [(e.EV_REL, e.REL_X, -29), (e.EV_REL, e.REL_Y, -1)],
                    [(e.EV_REL, e.REL_HWHEEL_HI_RES, -116), (e.EV_REL, e.REL_WHEEL_HI_RES, 4)])
        check_frame(stick, wheel, [(e.EV_REL, e.REL_X, -1), (e.EV_REL, e.REL_Y, -29)],
                    [(e.EV_REL, e.REL_HWHEEL_HI_RES, -4), (e.EV_REL, e.REL_HWHEEL, -1),
                     (e.EV_REL, e.REL_WHEEL_HI_RES, 116), (e.EV_REL, e.REL_WHEEL, 1)])
        for button in buttons:
            for state in (1, 0):
                click = (e.EV_KEY, button, state)
                check_frame(stick, wheel, [click], [click])
        # Overflow the physical reader while it is paused, then release the button.
        press = (e.EV_KEY, e.BTN_LEFT, 1)
        check_frame(stick, wheel, [press], [press])
        subprocess.run(["systemctl", "kill", "-s", "STOP", unit], check=True)
        stick.write(*release)
        stick.syn()
        for _ in range(2000):
            stick.write(e.EV_REL, e.REL_Y, 1)
            stick.syn()
        subprocess.run(["systemctl", "kill", "-s", "CONT", unit], check=True)
        for event in wheel.read_loop():
            if (event.type, event.code, event.value) == release:
                break
        assert e.BTN_LEFT not in wheel.active_keys()

subprocess.run(["udevadm", "settle"], check=True)
for _ in range(100):
    state = subprocess.check_output(["systemctl", "show", "-p", "ActiveState", "--value", unit], text=True)
    if state.strip() == "inactive":
        break
    time.sleep(0.05)
else:
    raise RuntimeError(f"{unit} stayed {state.strip()} after unplug")
