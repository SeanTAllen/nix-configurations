import subprocess
import time
from contextlib import closing, contextmanager
from pathlib import Path

from evdev import InputDevice, UInput, list_devices
from evdev import ecodes as e


def await_wheel():
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        for path in list_devices():
            wheel = InputDevice(path)
            if wheel.name == "TrackPoint scroll wheel" and e.BTN_LEFT in wheel.active_keys():
                return wheel
            wheel.close()
        time.sleep(0.05)
    raise RuntimeError("The virtual TrackPoint mouse never reported the left button down")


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


@contextmanager
def builtin_keyboard():
    with UInput({e.EV_KEY: [e.KEY_LEFTALT, e.KEY_RIGHTALT, e.KEY_LEFTMETA]}, name="Test built-in keyboard") as keyboard:
        subprocess.run(["udevadm", "settle"], check=True)
        assert Path("/dev/input/by-path/platform-i8042-serio-0-event-kbd").samefile(keyboard.device.path)
        with keyboard.device.grab_context():
            yield keyboard


def check_bump(stick, wheel):
    press = (e.EV_KEY, e.BTN_MIDDLE, 1)
    release = (e.EV_KEY, e.BTN_MIDDLE, 0)
    check_frame(stick, wheel, [(e.EV_REL, e.REL_X, 30), (e.EV_REL, e.REL_Y, 30), press], [press])
    check_frame(stick, wheel, [release], [release])


def check_buttons(stick, wheel):
    for button in buttons:
        for state in (1, 0):
            click = (e.EV_KEY, button, state)
            check_frame(stick, wheel, [click], [click])


buttons = [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE]
with UInput({e.EV_KEY: buttons, e.EV_REL: [e.REL_X, e.REL_Y]}, name="Test external stick",
            input_props=[e.INPUT_PROP_POINTING_STICK], bustype=e.BUS_USB) as external:
    props = properties(external.device)
    assert "ID_INPUT_POINTINGSTICK=1" in props
    assert "LIBINPUT_IGNORE_DEVICE=1" not in props
    assert not any("trackpoint-scroll@" in prop for prop in props)
    check_frame(external, external.device, [(e.EV_REL, e.REL_X, 7)], [(e.EV_REL, e.REL_X, 7)])

with (
    builtin_keyboard() as keyboard,
    UInput({e.EV_KEY: buttons, e.EV_REL: [e.REL_X, e.REL_Y]}, name="Test built-in stick",
           input_props=[e.INPUT_PROP_POINTING_STICK], bustype=e.BUS_I8042) as stick,
):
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
        check_bump(stick, wheel)
        for modifier in (e.KEY_RIGHTALT, e.KEY_LEFTMETA):
            keyboard.write(e.EV_KEY, modifier, 1)
            keyboard.syn()
            check_bump(stick, wheel)
            keyboard.write(e.EV_KEY, modifier, 0)
            keyboard.syn()
        keyboard.write(e.EV_KEY, e.KEY_LEFTALT, 1)
        keyboard.syn()
        check_buttons(stick, wheel)
        middle_down = (e.EV_KEY, e.BTN_MIDDLE, 1)
        middle_up = (e.EV_KEY, e.BTN_MIDDLE, 0)
        check_frame(stick, wheel, [(e.EV_REL, e.REL_X, -29), (e.EV_REL, e.REL_Y, -1), middle_down],
                    [(e.EV_REL, e.REL_HWHEEL_HI_RES, -116), (e.EV_REL, e.REL_WHEEL_HI_RES, 4), middle_down])
        check_frame(stick, wheel, [(e.EV_REL, e.REL_X, -1), (e.EV_REL, e.REL_Y, -29), middle_up],
                    [(e.EV_REL, e.REL_HWHEEL_HI_RES, -4), (e.EV_REL, e.REL_HWHEEL, -1),
                     (e.EV_REL, e.REL_WHEEL_HI_RES, 116), (e.EV_REL, e.REL_WHEEL, 1), middle_up])
        check_frame(stick, wheel, [(e.EV_REL, e.REL_X, 30)],
                    [(e.EV_REL, e.REL_HWHEEL_HI_RES, 120), (e.EV_REL, e.REL_HWHEEL, 1)])
        keyboard.write(e.EV_KEY, e.KEY_LEFTALT, 0)
        keyboard.syn()
        check_bump(stick, wheel)
        check_buttons(stick, wheel)
        # Force the reader to lose the release so it must recover the button state.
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
