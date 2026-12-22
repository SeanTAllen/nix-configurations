import fcntl
import logging
from pathlib import Path
import struct
import time


# Linux hidraw.h on x86_64. The feature reports have an ID and one data byte.
HIDIOCGRAWINFO = 0x80084803
HIDIOCGFEATURE = 0xC0024807
HIDIOCSFEATURE = 0xC0024806
SENSEL = (0x0018, 0x2C2F, 0x002D)
# Only use report 13 with Dolly's Button Press Threshold layout (levels 1–3).
THRESHOLD = bytes.fromhex("05 0d 85 0d 09 b0 35 6e 46 be 00 66 01 01 15 01 25 03 75 08 b1 03")
REPORT_ID = 13
FIRM = 3


def read_level(device):
    report = bytearray([REPORT_ID, 0])
    size = fcntl.ioctl(device, HIDIOCGFEATURE, report)
    if size != 2 or report[0] != REPORT_ID or report[1] not in (1, 2, 3):
        raise ValueError("Invalid click threshold report")
    return report[1]


def set_click_force(device):
    info = bytearray(8)
    fcntl.ioctl(device, HIDIOCGRAWINFO, info)
    if struct.unpack("=IHH", info) != SENSEL:
        raise ValueError("Unexpected touchpad identity")

    before = read_level(device)
    if before == FIRM:
        logging.info("Click threshold already at level %d", before)
        return

    logging.info("Requesting level %d from level %d", FIRM, before)
    # The descriptor marks the threshold as constant. Check what the pad kept.
    try:
        size = fcntl.ioctl(device, HIDIOCSFEATURE, bytearray([REPORT_ID, FIRM]))
        if size != 2:
            logging.warning("Click threshold write returned %d instead of 2", size)
    except OSError as error:
        logging.warning("Click threshold write failed: %s", error)
    time.sleep(0.3)
    after = read_level(device)
    if after != FIRM:
        logging.warning("Requested level %d, touchpad reports level %d", FIRM, after)
    else:
        logging.info("Click threshold changed from level %d to %d", before, after)


def main():
    pads = list(Path("/sys/bus/hid/devices").glob("0018:2C2F:002D.*/hidraw/hidraw*"))
    if not pads:
        return
    if len(pads) != 1:
        logging.warning("Found multiple matching hidraw nodes, leaving click force unchanged")
        return
    pad = pads[0]
    try:
        with (Path("/dev") / pad.name).open("r+b", buffering=0) as device:
            # Boot, wake and device detection can overlap.
            fcntl.flock(device, fcntl.LOCK_EX)
            descriptor = (pad.parents[1] / "report_descriptor").read_bytes()
            if THRESHOLD not in descriptor:
                raise ValueError("Unexpected click threshold descriptor")
            set_click_force(device)
    except (OSError, ValueError) as error:
        logging.warning("Cannot configure %s: %s", pad.name, error)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
