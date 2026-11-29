import fcntl
import json
import re
import subprocess
import time

from lifecycle import STATE, write_record


GRACE = 7 * 24 * 60 * 60


def query(path):
    data = subprocess.check_output(["incus", "query", "local:" + path], timeout=120)
    return json.loads(data)


def unused_images():
    images = query("/1.0/images?project=default&recursion=1")
    candidates = set()
    if not isinstance(images, list):
        raise ValueError("Incomplete image inventory")
    for image in images:
        fingerprint = image["fingerprint"]
        if not re.fullmatch("[0-9a-f]{64}", fingerprint):
            raise ValueError("Invalid image fingerprint")
        if not isinstance(image["aliases"], list) or not isinstance(image["properties"], dict):
            raise ValueError("Incomplete image metadata")
        if not image["aliases"] and image["properties"].get("pony.build-id"):
            candidates.add(fingerprint)

    instances = query("/1.0/instances?all-projects=true")
    if not isinstance(instances, list):
        raise ValueError("Incomplete instance inventory")
    for path in instances:
        separator = "&" if "?" in path else "?"
        guest = query(path + separator + "recursion=1")
        if guest["status"] == "Error":
            raise ValueError(f"Cannot inspect {path}")
        candidates.discard(guest["config"].get("volatile.base_image"))
        snapshots = guest["snapshots"]
        if snapshots is not None:
            if not isinstance(snapshots, list):
                raise ValueError(f"Incomplete snapshot inventory for {path}")
            for snapshot in snapshots:
                candidates.discard(snapshot["config"].get("volatile.base_image"))
    return candidates


def prune(directory):
    with (directory / "images.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = directory / "unused-images.json"
        previous = json.loads(path.read_text()) if path.exists() else {}
        if previous:
            write_record(path, {})
        now = int(time.time())
        observed = {fp: previous.get(fp, now) for fp in unused_images()}
        mature = {fp for fp, since in observed.items() if now - since >= GRACE}
        if mature:
            current = unused_images()
            observed = {fp: observed.get(fp, now) for fp in current}
        write_record(path, observed)
        for fp in sorted(mature & observed.keys()):
            subprocess.run(["incus", "query", "-X", "DELETE", "--wait",
                            f"local:/1.0/images/{fp}?project=default"],
                           timeout=180, check=True)
            del observed[fp]
            write_record(path, observed)
            print(f"Removed unused image {fp}", flush=True)


if __name__ == "__main__":
    prune(STATE)
