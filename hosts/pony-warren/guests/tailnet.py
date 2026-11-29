import json
from pathlib import Path
from urllib import error, parse, request


TAG = "tag:pony-warren-guest"


class Tailnet:
    def __init__(self, secrets):
        self.secrets = Path(secrets)
        self.token = None

    def call(self, method, path, data=None, *, missing_ok=False):
        base = "https://api.tailscale.com/api/v2/"
        if self.token is None:
            fields = {
                name: (self.secrets / name).read_text().strip()
                for name in ("client_id", "client_secret")
            }
            fields["grant_type"] = "client_credentials"
            auth = request.Request(base + "oauth/token", parse.urlencode(fields).encode())
            with request.urlopen(auth, timeout=30) as response:
                self.token = json.load(response)["access_token"]
        headers = {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"}
        body = None if data is None else json.dumps(data).encode()
        req = request.Request(base + path, body, headers, method=method)
        try:
            with request.urlopen(req, timeout=30) as response:
                return json.loads(response.read() or b"null")
        except error.HTTPError as exc:
            exc.close()
            if missing_ok and exc.code == 404:
                return None
            raise RuntimeError(f"Tailscale {method} {path} returned HTTP {exc.code}") from None

    def join_key(self):
        registration = {"reusable": False, "ephemeral": False, "preauthorized": True, "tags": [TAG]}
        return self.call("POST", "tailnet/-/keys", {
            "expirySeconds": 600, "capabilities": {"devices": {"create": registration}},
        })

    def revoke_key(self, key_id):
        self.call("DELETE", "tailnet/-/keys/" + parse.quote(key_id, safe=""), missing_ok=True)

    def devices(self):
        return self.call("GET", "tailnet/-/devices?fields=all")["devices"]

    def discover(self, marker):
        return self.find(self.devices(), marker)

    @staticmethod
    def find(devices, marker):
        matches = [d for d in devices if d["name"].split(".")[0] == marker and d.get("tags") == [TAG]]
        if len(matches) > 1:
            raise RuntimeError("More than one tagged device has the enrollment name")
        return matches[0] if matches else None

    @staticmethod
    def path(device_id):
        return "device/" + parse.quote(device_id, safe="")

    def device(self, device_id):
        device = self.call("GET", self.path(device_id) + "?fields=all", missing_ok=True)
        if device and (device["nodeId"] != device_id or device.get("tags") != [TAG]):
            raise RuntimeError("The saved device ID or ownership tag no longer matches")
        return device

    def rename(self, device_id, slot):
        self.call("POST", self.path(device_id) + "/name", {"name": slot})

    def remove(self, device_id):
        if self.device(device_id):
            self.call("DELETE", self.path(device_id), missing_ok=True)
