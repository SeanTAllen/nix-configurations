import json
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hosts/pony-services/zulip/enrollment"))
from broker import EnrollmentError, HOST, ISSUER, Zulip, enroll

port = int(sys.argv[1])
issuer = Zulip(ISSUER, Path(sys.argv[2]).read_text().strip(), port)
payload = {"name": "Enrollment fixture", "capability": secrets.token_hex(32)}
first = enroll(issuer, "test", payload)
assert first == enroll(issuer, "test", payload)
second = enroll(issuer, "other", payload)
assert second["email"] != first["email"] and second["key"] != first["key"]
third = enroll(issuer, "test", dict(payload, capability=secrets.token_hex(32)))
assert third["email"] != first["email"]
client = Zulip(first["email"], first["key"], port)
other = Zulip(second["email"], second["key"], port)
me, peer = client.get("users/me"), other.get("users/me")
assert me["user_id"] != peer["user_id"] and me["bot_owner_id"] == issuer.get("users/me")["user_id"]
status, result = client.request("messages", {"type": "direct", "to": json.dumps([peer["user_id"]]),
                                            "content": "Disposable enrollment test"})
assert status == 200, status
received = other.get(f"messages/{result['id']}")["message"]
assert received["sender_id"] == me["user_id"] and received["content"].find("Disposable enrollment test") >= 0
status, _ = issuer.request(f"bots/{me['user_id']}/api_key/regenerate", {})
assert status == 200, status
refreshed = enroll(issuer, "test", payload)
assert refreshed["key"] != first["key"] and refreshed["email"] == first["email"]
assert Zulip(refreshed["email"], refreshed["key"], port).get("users/me")["user_id"] == me["user_id"]
status, _ = client.request("users/me/subscriptions", {"subscriptions": json.dumps([{"name": "general"}])})
assert status == 401, status
current = Zulip(refreshed["email"], refreshed["key"], port)
status, _ = current.request("users/me/subscriptions", {"subscriptions": json.dumps([{"name": "general"}])})
assert status == 200, status
status, _ = issuer.request(f"bots/{me['user_id']}", method="DELETE")
assert status == 200, status
try:
    enroll(issuer, "test", payload)
except EnrollmentError:
    pass
else:
    raise AssertionError("A deactivated bot was issued a credential")
assert first["site"] == "https://" + HOST
try:
    enroll(issuer, "test", dict(payload, capability=first["email"]))
except EnrollmentError:
    pass
else:
    raise AssertionError("The bot's public email was accepted as a recovery credential")
