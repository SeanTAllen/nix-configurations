from contextlib import closing
import sys

from evdev import InputDevice, UInput, ecodes as e


class Wheel:
    def __init__(self, precise, legacy):
        self.precise = precise
        self.legacy = legacy
        self.remainder = 0

    def move(self, mouse, counts):
        units = counts * 4
        mouse.write(e.EV_REL, self.precise, units)
        total = self.remainder + units
        # A legacy wheel tick is 120 high-resolution units in either direction.
        ticks = abs(total) // 120
        if total < 0:
            ticks = -ticks
        self.remainder = total - 120 * ticks
        if ticks:
            mouse.write(e.EV_REL, self.legacy, ticks)


def sync_buttons(stick, mouse, buttons):
    held = stick.active_keys()
    for key in buttons:
        mouse.write(e.EV_KEY, key, int(key in held))
    mouse.syn()


def forward(stick, mouse, buttons):
    horizontal = Wheel(e.REL_HWHEEL_HI_RES, e.REL_HWHEEL)
    vertical = Wheel(e.REL_WHEEL_HI_RES, e.REL_WHEEL)
    dropped = False
    events = stick.read_loop()
    while True:
        event = next(events)
        if event.type == e.EV_SYN and event.code == e.SYN_DROPPED:
            dropped = True
            continue
        if dropped:
            if event.type == e.EV_SYN and event.code == e.SYN_REPORT:
                sync_buttons(stick, mouse, buttons)
                # Events already prefetched by this iterator predate the state snapshot.
                events = stick.read_loop()
                dropped = False
            continue
        if event.type == e.EV_REL and event.code == e.REL_X:
            horizontal.move(mouse, event.value)
        elif event.type == e.EV_REL and event.code == e.REL_Y:
            vertical.move(mouse, -event.value)
        elif event.type == e.EV_KEY and event.code in buttons:
            mouse.write_event(event)
        elif event.type == e.EV_SYN and event.code == e.SYN_REPORT:
            mouse.syn()


def main(path):
    with closing(InputDevice(path)) as stick:
        buttons = [key for key in stick.capabilities()[e.EV_KEY] if e.BTN_LEFT <= key <= e.BTN_TASK]
        # Advertise a mouse with wheels, but forward stick motion only as scroll events.
        axes = [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL, e.REL_WHEEL_HI_RES, e.REL_HWHEEL_HI_RES]
        with UInput({e.EV_KEY: buttons, e.EV_REL: axes}, name="TrackPoint scroll wheel", bustype=e.BUS_VIRTUAL) as mouse:
            # Start from the current button state after the virtual mouse appears.
            while stick.read_one() is not None:
                pass
            sync_buttons(stick, mouse, buttons)
            forward(stick, mouse, buttons)


if __name__ == "__main__":
    main(sys.argv[1])
