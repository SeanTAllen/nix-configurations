import base64
import hashlib
import http.client
import json
import os
import re
import signal
import sys
from pathlib import Path
from urllib.parse import quote, urlencode

HOST = "zulip.elephant-moth.ts.net"
ISSUER = "agent-enrollment@pony-services.invalid"
SECRET = Path("/run/secrets/zulip-enrollment-key")
DEFAULT_CHANNEL = "general"


class EnrollmentError(Exception):
    pass


class Zulip:
    def __init__(self, email, key, port=None):
        self.port = port
        self.authorization = "Basic " + base64.b64encode(f"{email}:{key}".encode()).decode()

    def request(self, path, fields=None, *, method=None):
        headers = {"Authorization": self.authorization}
        if self.port is None:
            conn = http.client.HTTPSConnection(HOST, timeout=8)
        else:
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
            headers.update({"Host": HOST, "X-Forwarded-Proto": "https", "X-Forwarded-For": "127.0.0.1"})
        body = None
        if fields is not None:
            body = urlencode(fields)
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        try:
            conn.request(method or ("GET" if fields is None else "POST"), "/api/v1/" + path, body, headers)
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def get(self, path):
        status, data = self.request(path)
        if status != 200 or data.get("result") != "success":
            raise EnrollmentError(f"Zulip lookup failed (HTTP {status}).")
        return data


def _has_channel(subscription, channel):
    if not isinstance(subscription, dict) or subscription.get("result") != "success":
        return False
    if subscription.get("unauthorized"):
        return False
    target = channel.lower()
    for field in ("subscribed", "already_subscribed"):
        entries = subscription.get(field)
        if isinstance(entries, dict):
            for channels in entries.values():
                if isinstance(channels, list) and any(
                    isinstance(name, str) and name.lower() == target for name in channels
                ):
                    return True
    return False


def enroll(api, environment, payload):
    required = {"name", "capability"}
    if not isinstance(payload, dict) or not required <= payload.keys() <= required | {"target", "expected_email"}:
        raise EnrollmentError("Expected a name and session capability.")
    target = {"environment": environment, "site": "https://" + HOST}
    legacy_request = environment == "wsl" and payload.keys() == required
    if not legacy_request and payload.get("target") != target:
        raise EnrollmentError("The SSH key or site does not match the saved enrollment environment.")
    name, cap = payload["name"], payload["capability"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,55}", name):
        raise EnrollmentError("Choose a 1–56 character name using letters, digits, space, '.', '_' or '-'.")
    if not isinstance(cap, str) or not re.fullmatch("[0-9a-f]{64}", cap):
        raise EnrollmentError("Invalid session capability.")
    digest = hashlib.sha256(f"v1:{environment}:{cap}".encode()).hexdigest()[:40]
    short = "agent-" + digest
    email = f"{short}-bot@{HOST}"
    if "expected_email" in payload and payload["expected_email"] != email:
        raise EnrollmentError("The saved session capability belongs to a different bot.")
    user_path = "users/" + quote(email, safe="")
    issuer = api.get("users/me")
    if issuer["is_bot"] or issuer["role"] != 400 or issuer["delivery_email"] != ISSUER:
        raise EnrollmentError("Enrollment requires its dedicated member credential.")
    status, result = api.request(user_path)
    if status != 200:
        if status not in (400, 404):
            raise EnrollmentError(f"Zulip bot lookup failed (HTTP {status}).")
        if "expected_email" in payload:
            raise EnrollmentError("The previously enrolled bot is missing.")
        status, _ = api.request("bots", {"short_name": short, "full_name": f"{name.strip()} ({digest[:8]})"})
        if status not in (200, 400):
            raise EnrollmentError(f"Zulip bot creation failed (HTTP {status}). Retry enrollment.")
        result = api.get(user_path)
    user = result["user"]
    if not (user["email"] == email and user["is_active"] and user["is_bot"]
            and user["bot_type"] == 1 and user["bot_owner_id"] == issuer["user_id"]):
        raise EnrollmentError("This address is unavailable for enrollment.")
    key = api.get(f"bots/{user['user_id']}/api_key")["api_key"]
    bot = Zulip(email, key, api.port)
    me = bot.get("users/me")
    if me["user_id"] != user["user_id"]:
        raise EnrollmentError("Bot identity verification failed.")
    status, stream = bot.request("get_stream_id?" + urlencode({"stream": DEFAULT_CHANNEL}))
    if status != 200 or not isinstance(stream, dict) or stream.get("result") != "success":
        raise EnrollmentError(f"Default channel '{DEFAULT_CHANNEL}' lookup failed (HTTP {status}).")
    status, subscription = bot.request(
        "users/me/subscriptions",
        {
            "subscriptions": json.dumps([{"name": DEFAULT_CHANNEL}]),
            "authorization_errors_fatal": "true",
        },
    )
    if status != 200 or not _has_channel(subscription, DEFAULT_CHANNEL):
        raise EnrollmentError(f"Default channel '{DEFAULT_CHANNEL}' subscription failed (HTTP {status}).")
    return {"site": "https://" + HOST, "email": email, "key": key}


def main():
    signal.alarm(45)
    if os.environ.get("SSH_ORIGINAL_COMMAND"):
        raise EnrollmentError("This account accepts enrollment requests on stdin only.")
    raw = sys.stdin.buffer.read(2049)
    if len(raw) > 2048:
        raise EnrollmentError("Enrollment request too large.")
    request = json.loads(raw)
    if request == {"operation": "check"}:
        reply = {"service": "zulip-enrollment", "site": "https://" + HOST, "environment": sys.argv[1]}
    else:
        reply = enroll(Zulip(ISSUER, SECRET.read_text().strip()), sys.argv[1], request)
    print(json.dumps(reply))


if __name__ == "__main__":
    try:
        main()
    except EnrollmentError as exc:
        sys.exit(str(exc))
    except (KeyError, OSError, ValueError, http.client.HTTPException):
        sys.exit("Enrollment failed. Check the issuer, API and request format.")
