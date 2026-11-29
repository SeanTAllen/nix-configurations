import json
from pathlib import Path
import subprocess


class Tailnet:
    state = Path("/run/warren-test-device")

    def __init__(self, secrets):
        assert (Path(secrets) / "client_secret").read_text().strip() == "test-secret"

    def join_key(self):
        return {"id": "key", "key": "guest-test-key"}

    def revoke_key(self, key_id):
        assert key_id == "key"

    def discover(self, marker):
        result = subprocess.run(
            ["incus", "file", "pull", "local:pony-warren-alpine-3-24/enrolled", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, check=False,
        )
        if result.returncode or result.stdout.strip() != marker:
            return None
        device = {"nodeId": "vm-device", "name": marker + ".test", "addresses": ["100.64.0.9"]}
        self.state.write_text(json.dumps(device))
        return device

    def device(self, device_id):
        assert device_id == "vm-device"
        return json.loads(self.state.read_text())

    def rename(self, device_id, slot):
        device = self.device(device_id)
        device["name"] = slot + ".test"
        self.state.write_text(json.dumps(device))

    def remove(self, device_id):
        self.device(device_id)
        self.state.unlink()
