import base64
import contextlib
import fcntl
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
LOCK_PATH = Path("/run/zulip-enrollment/enroll.lock")
DEFAULT_CHANNEL = "general"
# Older bots have this suffix. Enrollment blocks their base display names.
LEGACY_SUFFIX = re.compile(r" \([0-9a-f]{8}\)$")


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
        if status != 200 or not isinstance(data, dict) or data.get("result") != "success":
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


def _normalize_name(value):
    return " ".join(value.split()).casefold()


def _existing_names(api):
    data = api.get("users")
    members = data.get("members")
    if not isinstance(members, list):
        raise EnrollmentError("Zulip user list lookup returned an unexpected response.")
    names = set()
    for member in members:
        if not isinstance(member, dict) or not isinstance(member.get("full_name"), str):
            raise EnrollmentError("Zulip user list lookup returned an unexpected response.")
        normalized = _normalize_name(member["full_name"])
        names.add(normalized)
        if member.get("is_bot") is True:
            names.add(LEGACY_SUFFIX.sub("", normalized))
    return names


def _lookup_bot(api, user_path):
    status, result = api.request(user_path)
    if status == 200:
        if (
            isinstance(result, dict)
            and result.get("result") == "success"
            and isinstance(result.get("user"), dict)
        ):
            return result["user"], 200
        raise EnrollmentError("Zulip bot lookup returned an unexpected response.")
    if status in (400, 404):
        return None, status
    raise EnrollmentError(f"Zulip bot lookup failed (HTTP {status}).")


@contextlib.contextmanager
def _locked(path):
    try:
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    except OSError:
        raise EnrollmentError("Enrollment lock unavailable.") from None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError:
            raise EnrollmentError("Enrollment lock unavailable.") from None
        yield
    finally:
        os.close(fd)


def enroll(api, environment, payload, *, lock_path=LOCK_PATH):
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
    display_name = " ".join(name.split())
    digest = hashlib.sha256(f"v1:{environment}:{cap}".encode()).hexdigest()[:40]
    short = "agent-" + digest
    email = f"{short}-bot@{HOST}"
    if "expected_email" in payload and payload["expected_email"] != email:
        raise EnrollmentError("The saved session capability belongs to a different bot.")
    user_path = "users/" + quote(email, safe="")
    issuer = api.get("users/me")
    if issuer["is_bot"] or issuer["role"] != 400 or issuer["delivery_email"] != ISSUER:
        raise EnrollmentError("Enrollment requires its dedicated member credential.")
    user, _ = _lookup_bot(api, user_path)
    if user is None:
        if "expected_email" in payload:
            raise EnrollmentError("The previously enrolled bot is missing.")
        create_status = None
        with _locked(lock_path):
            user, _ = _lookup_bot(api, user_path)
            if user is None:
                if _normalize_name(display_name) in _existing_names(api):
                    raise EnrollmentError(
                        "Display name is already in use. Choose another name and retry enrollment."
                    )
                create_status, create_body = api.request(
                    "bots", {"short_name": short, "full_name": display_name}
                )
                if create_status == 200:
                    if not isinstance(create_body, dict) or create_body.get("result") != "success":
                        raise EnrollmentError("Zulip bot creation failed (HTTP 200). Retry enrollment.")
                elif create_status != 400:
                    raise EnrollmentError(
                        f"Zulip bot creation failed (HTTP {create_status}). Retry enrollment."
                    )
        if user is None:
            user, lookup_status = _lookup_bot(api, user_path)
            if user is None:
                if create_status == 400:
                    raise EnrollmentError("Zulip bot creation failed (HTTP 400). Retry enrollment.")
                raise EnrollmentError(f"Zulip bot lookup failed (HTTP {lookup_status}).")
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


def _timeout(signum, frame):
    raise EnrollmentError("Enrollment timed out.")


def main():
    os.umask(0o077)
    signal.signal(signal.SIGALRM, _timeout)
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
