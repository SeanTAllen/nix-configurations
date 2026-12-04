import base64
import hashlib
import http.server
import importlib.util
import json
import threading
import unittest
import urllib.parse
from pathlib import Path


BROKER_PATH = (
    Path(__file__).resolve().parents[1]
    / "hosts/pony-services/zulip/enrollment/broker.py"
)


def load_broker():
    spec = importlib.util.spec_from_file_location("zulip_enrollment_broker", BROKER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def basic_auth(email, key):
    return "Basic " + base64.b64encode(f"{email}:{key}".encode()).decode()


class FakeZulipServer:
    def __init__(
        self,
        *,
        issuer_email,
        issuer_key,
        bot_email,
        bot_key,
        bot_exists=False,
        bot_me_user_id=42,
        stream_status=200,
        stream_payload=None,
        sub_responses=None,
    ):
        self.issuer_auth = basic_auth(issuer_email, issuer_key)
        self.bot_auth = basic_auth(bot_email, bot_key)
        self.issuer_email = issuer_email
        self.bot_email = bot_email
        self.bot_key = bot_key
        self.bot_exists = bot_exists
        self.bot_me_user_id = bot_me_user_id
        self.stream_status = stream_status
        self.stream_payload = stream_payload if stream_payload is not None else {
            "result": "success",
            "stream_id": 1,
        }
        self.sub_responses = list(sub_responses) if sub_responses is not None else [
            (
                200,
                {
                    "result": "success",
                    "subscribed": {"42": ["general"]},
                    "already_subscribed": {},
                },
            )
        ]
        self.requests = []
        state = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def _handle(self, method):
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length).decode("utf-8") if length else ""
                auth = self.headers.get("Authorization")
                content_type = self.headers.get("Content-Type")
                state.requests.append((method, self.path, auth, content_type, raw_body))

                user_path = "/api/v1/users/" + urllib.parse.quote(state.bot_email, safe="")
                if method == "GET" and self.path == "/api/v1/users/me":
                    if auth == state.issuer_auth:
                        self._reply(200, {
                            "result": "success",
                            "user_id": 10,
                            "is_bot": False,
                            "role": 400,
                            "delivery_email": state.issuer_email,
                        })
                    elif auth == state.bot_auth:
                        self._reply(200, {
                            "result": "success",
                            "user_id": state.bot_me_user_id,
                            "is_bot": True,
                        })
                    else:
                        self._reply(401, {"result": "error", "msg": "Unauthorized"})
                elif method == "GET" and self.path == user_path:
                    if state.bot_exists:
                        self._reply(200, {
                            "result": "success",
                            "user": {
                                "user_id": 42,
                                "email": state.bot_email,
                                "is_active": True,
                                "is_bot": True,
                                "bot_type": 1,
                                "bot_owner_id": 10,
                            },
                        })
                    else:
                        self._reply(404, {"result": "error", "msg": "No such user"})
                elif method == "POST" and self.path == "/api/v1/bots":
                    state.bot_exists = True
                    self._reply(200, {"result": "success", "api_key": state.bot_key})
                elif method == "GET" and self.path == "/api/v1/bots/42/api_key":
                    self._reply(200, {"result": "success", "api_key": state.bot_key})
                elif method == "GET" and self.path == "/api/v1/get_stream_id?stream=general":
                    self._reply(state.stream_status, state.stream_payload)
                elif method == "POST" and self.path == "/api/v1/users/me/subscriptions":
                    status, payload = (
                        state.sub_responses.pop(0)
                        if len(state.sub_responses) > 1
                        else state.sub_responses[0]
                    )
                    self._reply(status, payload)
                else:
                    self._reply(500, {"result": "error", "msg": f"Unexpected {method} {self.path}"})

            def _reply(self, status, payload):
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()


class ZulipBrokerTests(unittest.TestCase):
    def setUp(self):
        self.broker = load_broker()
        self.issuer_key = "a" * 32
        self.bot_key = "b" * 32
        self.cap = "0123456789abcdef" * 4
        self.env = "test"
        digest = hashlib.sha256(f"v1:{self.env}:{self.cap}".encode()).hexdigest()[:40]
        self.bot_email = f"agent-{digest}-bot@{self.broker.HOST}"
        self.payload = {
            "name": "Test Bot",
            "capability": self.cap,
            "target": {"environment": self.env, "site": "https://" + self.broker.HOST},
        }

    def start_server(self, **kwargs):
        fake = FakeZulipServer(
            issuer_email=self.broker.ISSUER,
            issuer_key=self.issuer_key,
            bot_email=self.bot_email,
            bot_key=self.bot_key,
            **kwargs,
        )
        self.addCleanup(fake.close)
        return fake

    def test_new_bot_looks_up_and_subscribes_to_general_after_identity_check(self):
        fake = self.start_server(bot_exists=False)
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)

        reply = self.broker.enroll(api, self.env, self.payload)

        self.assertEqual(
            reply,
            {"site": "https://" + self.broker.HOST, "email": self.bot_email, "key": self.bot_key},
        )
        me_indices = [
            i for i, (m, p, auth, _, _) in enumerate(fake.requests)
            if m == "GET" and p == "/api/v1/users/me" and auth == fake.bot_auth
        ]
        lookup_requests = [
            (i, auth)
            for i, (m, p, auth, _, _) in enumerate(fake.requests)
            if m == "GET" and p == "/api/v1/get_stream_id?stream=general"
        ]
        sub_requests = [
            (i, auth, ct, body)
            for i, (m, p, auth, ct, body) in enumerate(fake.requests)
            if m == "POST" and p == "/api/v1/users/me/subscriptions"
        ]
        self.assertEqual(len(me_indices), 1)
        self.assertEqual(len(lookup_requests), 1)
        self.assertEqual(len(sub_requests), 1)
        lookup_idx, lookup_auth = lookup_requests[0]
        sub_idx, sub_auth, sub_ct, sub_body = sub_requests[0]
        self.assertGreater(lookup_idx, me_indices[0])
        self.assertEqual(lookup_auth, fake.bot_auth)
        self.assertGreater(sub_idx, lookup_idx)
        self.assertEqual(sub_auth, fake.bot_auth)
        self.assertNotEqual(sub_auth, fake.issuer_auth)
        self.assertEqual(sub_ct, "application/x-www-form-urlencoded")
        form = urllib.parse.parse_qs(sub_body)
        self.assertEqual(json.loads(form["subscriptions"][0]), [{"name": "general"}])
        self.assertEqual(form["authorization_errors_fatal"], ["true"])

    def test_existing_bot_reenrollment_subscribes_idempotently(self):
        fake = self.start_server(
            bot_exists=True,
            sub_responses=[
                (
                    200,
                    {
                        "result": "success",
                        "subscribed": {},
                        "already_subscribed": {"42": ["general"]},
                    },
                )
            ],
        )
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)

        reply = self.broker.enroll(
            api,
            self.env,
            dict(self.payload, expected_email=self.bot_email),
        )

        self.assertEqual(reply["email"], self.bot_email)
        sub_requests = [
            (auth, body)
            for m, p, auth, _, body in fake.requests
            if m == "POST" and p == "/api/v1/users/me/subscriptions"
        ]
        self.assertEqual(len(sub_requests), 1)
        self.assertEqual(sub_requests[0][0], fake.bot_auth)
        form = urllib.parse.parse_qs(sub_requests[0][1])
        self.assertEqual(json.loads(form["subscriptions"][0]), [{"name": "general"}])

    def test_missing_default_channel_fails_without_subscribing(self):
        fake = self.start_server(
            bot_exists=True,
            stream_status=400,
            stream_payload={"result": "error", "msg": "Invalid channel name 'general'"},
        )
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)

        with self.assertRaises(self.broker.EnrollmentError) as ctx:
            self.broker.enroll(api, self.env, self.payload)
        self.assertIn("'general' lookup failed", str(ctx.exception))
        self.assertIn("400", str(ctx.exception))
        sub_requests = [
            p for m, p, _, _, _ in fake.requests
            if m == "POST" and p == "/api/v1/users/me/subscriptions"
        ]
        self.assertEqual(sub_requests, [])

    def test_subscription_failures_raise_enrollment_error(self):
        cases = [
            ("http_400_error", 400, {"result": "error", "msg": "Unable to subscribe"}),
            (
                "http_500_with_success_body",
                500,
                {"result": "success", "subscribed": {"42": ["general"]}, "already_subscribed": {}},
            ),
            ("http_200_error_result", 200, {"result": "error", "msg": "Rejected"}),
            ("http_200_non_dict_json", 200, None),
            (
                "http_200_unauthorized",
                200,
                {
                    "result": "success",
                    "subscribed": {},
                    "already_subscribed": {},
                    "unauthorized": ["general"],
                },
            ),
            (
                "http_200_channel_absent",
                200,
                {"result": "success", "subscribed": {}, "already_subscribed": {}},
            ),
        ]
        for label, status, payload in cases:
            with self.subTest(case=label):
                fake = self.start_server(bot_exists=True, sub_responses=[(status, payload)])
                api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)
                with self.assertRaises(self.broker.EnrollmentError) as ctx:
                    self.broker.enroll(api, self.env, self.payload)
                self.assertIn("'general' subscription failed", str(ctx.exception))
                self.assertIn(str(status), str(ctx.exception))

    def test_partial_failure_after_bot_creation_recovers_on_retry(self):
        fake = self.start_server(
            bot_exists=False,
            sub_responses=[
                (503, {"result": "error", "msg": "Service unavailable"}),
                (
                    200,
                    {
                        "result": "success",
                        "subscribed": {"42": ["general"]},
                        "already_subscribed": {},
                    },
                ),
            ],
        )
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)

        with self.assertRaises(self.broker.EnrollmentError) as ctx:
            self.broker.enroll(api, self.env, self.payload)
        self.assertIn("503", str(ctx.exception))
        self.assertTrue(fake.bot_exists)

        reply = self.broker.enroll(api, self.env, self.payload)
        self.assertEqual(reply["email"], self.bot_email)
        bot_creates = [p for m, p, _, _, _ in fake.requests if m == "POST" and p == "/api/v1/bots"]
        self.assertEqual(len(bot_creates), 1)

    def test_identity_mismatch_stops_before_lookup_or_subscribing(self):
        fake = self.start_server(bot_exists=True, bot_me_user_id=999)
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)

        with self.assertRaises(self.broker.EnrollmentError) as ctx:
            self.broker.enroll(api, self.env, self.payload)
        self.assertIn("identity verification failed", str(ctx.exception))
        followups = [
            p for _, p, _, _, _ in fake.requests
            if p in ("/api/v1/get_stream_id?stream=general", "/api/v1/users/me/subscriptions")
        ]
        self.assertEqual(followups, [])


if __name__ == "__main__":
    unittest.main()
