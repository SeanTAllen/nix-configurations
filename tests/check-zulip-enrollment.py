import json
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hosts/pony-services/zulip/enrollment"))
from broker import EnrollmentError, HOST, ISSUER, Zulip, enroll

port = int(sys.argv[1])
issuer = Zulip(ISSUER, Path(sys.argv[2]).read_text().strip(), port)
general_id = issuer.get("get_stream_id?stream=general")["stream_id"]
legacy_payload = {"name": "Enrollment fixture", "capability": secrets.token_hex(32)}
target = {"environment": "test", "site": "https://" + HOST}
payload = dict(legacy_payload, target=target)
try:
    enroll(issuer, "test", legacy_payload)
except EnrollmentError as err:
    assert "saved enrollment environment" in str(err)
else:
    raise AssertionError("Dynamic enrollment without a target was accepted")
first = enroll(issuer, "test", payload)
assert first == enroll(issuer, "test", payload)
second = enroll(issuer, "wsl", legacy_payload)
assert second["email"] != first["email"] and second["key"] != first["key"]
third = enroll(issuer, "test", dict(payload, capability=secrets.token_hex(32)))
assert third["email"] != first["email"]
client = Zulip(first["email"], first["key"], port)
other = Zulip(second["email"], second["key"], port)
me, peer = client.get("users/me"), other.get("users/me")
assert me["user_id"] != peer["user_id"] and me["bot_owner_id"] == issuer.get("users/me")["user_id"]
assert general_id in [s["stream_id"] for s in client.get("users/me/subscriptions")["subscriptions"]]
assert general_id in [s["stream_id"] for s in other.get("users/me/subscriptions")["subscriptions"]]
status, result = client.request("messages", {"type": "direct", "to": json.dumps([peer["user_id"]]),
                                            "content": "Disposable enrollment test"})
assert status == 200, status
received = other.get(f"messages/{result['id']}")["message"]
assert received["sender_id"] == me["user_id"] and received["content"].find("Disposable enrollment test") >= 0
channel_name = "coordination-" + secrets.token_hex(6)
status, result = client.request("users/me/subscriptions", {"subscriptions": json.dumps([
    {"name": channel_name, "description": "Coordinate fixture work"},
])})
assert status == 200, (status, result.get("msg"))
created, = [s for s in client.get("users/me/subscriptions")["subscriptions"] if s["name"] == channel_name]
assert created["description"] == "Coordinate fixture work"
channel = created["stream_id"]
status, result = client.request("users/me/subscriptions", {"subscriptions": json.dumps([{"name": channel_name}]),
                                                          "principals": json.dumps([peer["user_id"]])})
assert status == 200, (status, result.get("msg"))
assert channel in [s["stream_id"] for s in other.get("users/me/subscriptions")["subscriptions"]]
status, posted = client.request("messages", {"type": "channel", "to": channel_name, "topic": "handoff", "content": "Ready"})
assert status == 200 and other.get(f"messages/{posted['id']}")["message"]["sender_id"] == me["user_id"]
status, reply = other.request("messages", {"type": "channel", "to": channel_name, "topic": "handoff", "content": "Received"})
assert status == 200
message = client.get(f"messages/{reply['id']}")["message"]
assert message["stream_id"] == channel and message["subject"] == "handoff" and message["sender_id"] == peer["user_id"]
status, result = client.request("users/me/subscriptions", {"subscriptions": json.dumps(["general"])}, method="DELETE")
assert status == 200, (status, result.get("msg"))
assert general_id not in [s["stream_id"] for s in client.get("users/me/subscriptions")["subscriptions"]]
status, _ = issuer.request(f"bots/{me['user_id']}/api_key/regenerate", {})
assert status == 200, status
saved_bots = issuer.get("bots")["bots"]
for wrong_env, wrong_site in [("other", target["site"]), ("test", "https://other.example.invalid")]:
    try:
        enroll(issuer, "test", dict(payload, capability=secrets.token_hex(32),
                                   target={"environment": wrong_env, "site": wrong_site}))
    except EnrollmentError as err:
        assert "saved enrollment environment" in str(err)
    else:
        raise AssertionError("Mismatched target was accepted")
try:
    enroll(issuer, "test", dict(payload, capability=secrets.token_hex(32), expected_email=first["email"]))
except EnrollmentError as err:
    assert "different bot" in str(err)
else:
    raise AssertionError("Mismatched recovery credentials were accepted")
assert issuer.get("bots")["bots"] == saved_bots
refreshed = enroll(issuer, "test", dict(payload, expected_email=first["email"]))
assert refreshed["key"] != first["key"] and refreshed["email"] == first["email"]
current = Zulip(refreshed["email"], refreshed["key"], port)
assert current.get("users/me")["user_id"] == me["user_id"]
assert general_id in [s["stream_id"] for s in current.get("users/me/subscriptions")["subscriptions"]]
status, _ = client.request("users/me/subscriptions", {"subscriptions": json.dumps([{"name": "general"}])})
assert status == 401, status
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
