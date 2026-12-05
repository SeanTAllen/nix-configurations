import base64
import concurrent.futures
import fcntl
import hashlib
import http.server
import importlib.util
import json
import os
import signal
import tempfile
import threading
import time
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
        host="zulip.elephant-moth.ts.net",
        bot_exists=False,
        bot_full_name="Test Bot",
        bot_me_user_id=42,
        members=None,
        users_response=None,
        user_lookup_responses=None,
        bot_create_response=None,
        stream_status=200,
        stream_payload=None,
        sub_responses=None,
        on_request=None,
    ):
        self.lock = threading.Lock()
        self.host = host
        self.issuer_auth = basic_auth(issuer_email, issuer_key)
        self.bot_auth = basic_auth(bot_email, bot_key)
        self.issuer_email = issuer_email
        self.bot_email = bot_email
        self.bot_key = bot_key
        self.bot_me_user_id = bot_me_user_id
        self.next_user_id = 42
        self.bots = {}
        self.bots_by_id = {}
        self.bots_by_auth = {}
        self.members = list(members) if members is not None else [
            {
                "user_id": 10,
                "email": issuer_email,
                "full_name": "Agent Enrollment",
                "is_active": True,
                "is_bot": False,
            }
        ]
        if bot_exists:
            self._register_bot(bot_email, bot_key, bot_full_name, user_id=42)
            self.next_user_id = 43
        self.users_response = users_response
        self.user_lookup_responses = (
            list(user_lookup_responses) if user_lookup_responses is not None else None
        )
        self.bot_create_response = bot_create_response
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
        self.on_request = on_request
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
                if state.on_request is not None:
                    state.on_request(method, self.path, auth, raw_body)

                with state.lock:
                    state.requests.append((method, self.path, auth, content_type, raw_body))

                    if method == "GET" and self.path == "/api/v1/users/me":
                        if auth == state.issuer_auth:
                            status, payload = 200, {
                                "result": "success",
                                "user_id": 10,
                                "is_bot": False,
                                "role": 400,
                                "delivery_email": state.issuer_email,
                            }
                        elif auth in state.bots_by_auth:
                            bot = state.bots_by_auth[auth]
                            me_id = (
                                state.bot_me_user_id
                                if bot["email"] == state.bot_email
                                else bot["user_id"]
                            )
                            status, payload = 200, {
                                "result": "success",
                                "user_id": me_id,
                                "is_bot": True,
                            }
                        else:
                            status, payload = 401, {"result": "error", "msg": "Unauthorized"}
                    elif method == "GET" and self.path == "/api/v1/users":
                        if state.users_response is not None:
                            status, payload = state.users_response
                        else:
                            status, payload = 200, {
                                "result": "success",
                                "members": list(state.members),
                            }
                    elif method == "GET" and self.path.startswith("/api/v1/users/"):
                        if state.user_lookup_responses:
                            status, payload = state.user_lookup_responses.pop(0)
                        else:
                            email = urllib.parse.unquote(self.path[len("/api/v1/users/"):])
                            bot = state.bots.get(email)
                            if bot is not None:
                                status, payload = 200, {
                                    "result": "success",
                                    "user": {
                                        "user_id": bot["user_id"],
                                        "email": bot["email"],
                                        "full_name": bot["full_name"],
                                        "is_active": True,
                                        "is_bot": True,
                                        "bot_type": 1,
                                        "bot_owner_id": 10,
                                    },
                                }
                            else:
                                status, payload = 404, {"result": "error", "msg": "No such user"}
                    elif method == "POST" and self.path == "/api/v1/bots":
                        if state.bot_create_response is not None:
                            status, payload = state.bot_create_response
                        else:
                            form = urllib.parse.parse_qs(raw_body)
                            short_name = form["short_name"][0]
                            full_name = form["full_name"][0]
                            email = f"{short_name}-bot@{state.host}"
                            if email in state.bots:
                                status, payload = 400, {"result": "error", "msg": "Bot exists"}
                            else:
                                key = (
                                    state.bot_key
                                    if email == state.bot_email
                                    else hashlib.sha256(email.encode()).hexdigest()[:32]
                                )
                                uid = state.next_user_id
                                state.next_user_id += 1
                                state._register_bot(email, key, full_name, user_id=uid)
                                status, payload = 200, {"result": "success", "api_key": key}
                    elif method == "GET" and self.path.startswith("/api/v1/bots/") and self.path.endswith("/api_key"):
                        uid = int(self.path.split("/")[4])
                        bot = state.bots_by_id.get(uid)
                        if bot is not None:
                            status, payload = 200, {"result": "success", "api_key": bot["key"]}
                        else:
                            status, payload = 404, {"result": "error", "msg": "No such bot"}
                    elif method == "GET" and self.path == "/api/v1/get_stream_id?stream=general":
                        status, payload = state.stream_status, state.stream_payload
                    elif method == "POST" and self.path == "/api/v1/users/me/subscriptions":
                        status, payload = (
                            state.sub_responses.pop(0)
                            if len(state.sub_responses) > 1
                            else state.sub_responses[0]
                        )
                    else:
                        status, payload = 500, {
                            "result": "error",
                            "msg": f"Unexpected {method} {self.path}",
                        }

                self._reply(status, payload)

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

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_port
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        self.thread.start()

    def _register_bot(self, email, key, full_name, *, user_id):
        bot = {
            "user_id": user_id,
            "email": email,
            "key": key,
            "full_name": full_name,
        }
        self.bots[email] = bot
        self.bots_by_id[user_id] = bot
        self.bots_by_auth[basic_auth(email, key)] = bot
        self.members.append(
            {
                "user_id": user_id,
                "email": email,
                "full_name": full_name,
                "is_active": True,
                "is_bot": True,
            }
        )

    @property
    def bot_exists(self):
        with self.lock:
            return self.bot_email in self.bots

    def close(self):
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()


class ZulipBrokerTests(unittest.TestCase):
    def setUp(self):
        self.broker = load_broker()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lock_path = Path(self.tmp.name) / "enroll.lock"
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
            host=self.broker.HOST,
            **kwargs,
        )
        self.addCleanup(fake.close)
        return fake

    def enroll(self, api, payload=None, *, lock_path=None):
        return self.broker.enroll(
            api,
            self.env,
            self.payload if payload is None else payload,
            lock_path=self.lock_path if lock_path is None else lock_path,
        )

    def _make_fast_path_barrier_hook(self, *, users_delay=0.0):
        barrier = threading.Barrier(2, timeout=5)
        fast_path_hits = 0
        hit_lock = threading.Lock()

        def on_request(method, path, auth, raw_body):
            nonlocal fast_path_hits
            if method == "GET" and path.startswith("/api/v1/users/agent-"):
                should_wait = False
                with hit_lock:
                    if fast_path_hits < 2:
                        fast_path_hits += 1
                        should_wait = True
                if should_wait:
                    barrier.wait()
            elif users_delay and method == "GET" and path == "/api/v1/users":
                time.sleep(users_delay)

        return on_request

    def _assert_lock_is_free(self, path):
        fd = os.open(path, os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)

    def _assert_lock_is_held(self, path):
        fd = os.open(path, os.O_RDWR)
        try:
            with self.assertRaises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)

    def test_new_bot_uses_canonical_display_name_and_subscribes_to_general(self):
        fake = self.start_server(bot_exists=False)
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)

        reply = self.enroll(api, dict(self.payload, name="Bob   Jones "))

        self.assertEqual(
            reply,
            {"site": "https://" + self.broker.HOST, "email": self.bot_email, "key": self.bot_key},
        )
        self.assertEqual(fake.bots[self.bot_email]["full_name"], "Bob Jones")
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

    def test_duplicate_display_name_is_rejected_without_creating_bot(self):
        cases = [
            ("exact_bot", {"full_name": "Bob Jones", "is_active": True, "is_bot": True}, "Bob Jones"),
            ("case_insensitive", {"full_name": "Bob Jones", "is_active": True, "is_bot": True}, "bob JONES"),
            ("existing_multi_space", {"full_name": "Bob   Jones", "is_active": True, "is_bot": True}, "Bob Jones"),
            ("requested_multi_space", {"full_name": "Bob Jones", "is_active": True, "is_bot": True}, "Bob   Jones"),
            ("requested_trailing_space", {"full_name": "Bob Jones", "is_active": True, "is_bot": True}, "Bob Jones "),
            ("inactive_bot", {"full_name": "Bob Jones", "is_active": False, "is_bot": True}, "Bob Jones"),
            ("human_user", {"full_name": "Sean T Allen", "is_active": True, "is_bot": False}, "Sean T Allen"),
            ("legacy_suffix_bot", {"full_name": "Bob Jones (a1b2c3d4)", "is_active": True, "is_bot": True}, "Bob Jones"),
            (
                "legacy_suffix_uppercase_spaces",
                {"full_name": "Bob   Jones  (A1B2C3D4)", "is_active": True, "is_bot": True},
                "Bob Jones",
            ),
            ("unicode_casefold", {"full_name": "Straße", "is_active": True, "is_bot": False}, "Strasse"),
        ]
        for label, existing, requested in cases:
            with self.subTest(case=label):
                fake = self.start_server(bot_exists=False, members=[existing])
                api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)
                with self.assertRaises(self.broker.EnrollmentError) as ctx:
                    self.enroll(api, dict(self.payload, name=requested))
                self.assertIn("already in use", str(ctx.exception))
                bot_creates = [p for m, p, _, _, _ in fake.requests if m == "POST" and p == "/api/v1/bots"]
                self.assertEqual(bot_creates, [])

    def test_non_colliding_similar_names_and_non_legacy_suffixes_are_accepted(self):
        members = [
            {"full_name": "Bob", "is_active": True, "is_bot": True},
            {"full_name": "Bob Jones 2", "is_active": True, "is_bot": True},
            {"full_name": "Bob Jones (team)", "is_active": True, "is_bot": True},
            {"full_name": "Bob Jones (1234567)", "is_active": True, "is_bot": True},
            {"full_name": "Bob Jones (123456789)", "is_active": True, "is_bot": True},
            {"full_name": "Bob Jones (1234567g)", "is_active": True, "is_bot": True},
            {"full_name": "Bob Jones (a1b2c3d4) extra", "is_active": True, "is_bot": True},
            {"full_name": "Bob Jones (a1b2c3d4)", "is_active": True, "is_bot": False},
        ]
        fake = self.start_server(bot_exists=False, members=members)
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)

        reply = self.enroll(api, dict(self.payload, name="Bob Jones"))
        self.assertEqual(reply["email"], self.bot_email)
        self.assertEqual(fake.bots[self.bot_email]["full_name"], "Bob Jones")

        for suffix, requested in (("prefix_name", "Bob"), ("numbered_name", "Bob Jones 2")):
            with self.subTest(case=suffix):
                existing = [
                    {"full_name": "Bob Jones", "is_active": True, "is_bot": True},
                    {"full_name": "Bob Jones (a1b2c3d4)", "is_active": True, "is_bot": True},
                ]
                other_fake = self.start_server(bot_exists=False, members=existing)
                other_api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, other_fake.port)
                other_reply = self.enroll(other_api, dict(self.payload, name=requested))
                self.assertEqual(other_reply["email"], self.bot_email)
                self.assertEqual(other_fake.bots[self.bot_email]["full_name"], requested)

    def test_malformed_and_error_users_response_raises_enrollment_error_without_creating_bot(self):
        cases = [
            ("http_500", (500, {"result": "error", "members": []}), "Zulip lookup failed (HTTP 500)"),
            ("http_200_error_result", (200, {"result": "error", "members": []}), "Zulip lookup failed (HTTP 200)"),
            ("non_dict_json", (200, ["unexpected"]), "Zulip lookup failed (HTTP 200)"),
            ("missing_members", (200, {"result": "success"}), "unexpected response"),
            ("non_list_members", (200, {"result": "success", "members": "bad"}), "unexpected response"),
            ("non_dict_member", (200, {"result": "success", "members": ["bad"]}), "unexpected response"),
            ("missing_full_name", (200, {"result": "success", "members": [{"user_id": 1}]}), "unexpected response"),
            ("non_str_full_name", (200, {"result": "success", "members": [{"full_name": 123}]}), "unexpected response"),
        ]
        for label, users_response, expected_msg in cases:
            with self.subTest(case=label):
                fake = self.start_server(bot_exists=False, users_response=users_response)
                api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)
                with self.assertRaises(self.broker.EnrollmentError) as ctx:
                    self.enroll(api)
                self.assertIn(expected_msg, str(ctx.exception))
                users_lookups = [p for m, p, _, _, _ in fake.requests if m == "GET" and p == "/api/v1/users"]
                self.assertEqual(len(users_lookups), 1)
                bot_creates = [p for m, p, _, _, _ in fake.requests if m == "POST" and p == "/api/v1/bots"]
                self.assertEqual(bot_creates, [])

    def test_bot_lookup_errors_and_malformed_200_responses_raise_enrollment_error(self):
        cases = [
            ("locked_recheck_503", [(404, {"result": "error"}), (503, {"result": "error"})], "Zulip bot lookup failed (HTTP 503)"),
            ("fast_path_null_200", [(200, None)], "unexpected response"),
            ("fast_path_list_200", [(200, ["unexpected"])], "unexpected response"),
            ("fast_path_error_200", [(200, {"result": "error", "msg": "bad"})], "unexpected response"),
            ("fast_path_non_dict_user", [(200, {"result": "success", "user": None})], "unexpected response"),
            ("locked_recheck_null_200", [(404, {"result": "error"}), (200, None)], "unexpected response"),
        ]
        for label, lookup_responses, expected_msg in cases:
            with self.subTest(case=label):
                fake = self.start_server(bot_exists=False, user_lookup_responses=lookup_responses)
                api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)
                with self.assertRaises(self.broker.EnrollmentError) as ctx:
                    self.enroll(api)
                self.assertIn(expected_msg, str(ctx.exception))
                users_lookups = [p for m, p, _, _, _ in fake.requests if m == "GET" and p == "/api/v1/users"]
                self.assertEqual(users_lookups, [])
                bot_creates = [p for m, p, _, _, _ in fake.requests if m == "POST" and p == "/api/v1/bots"]
                self.assertEqual(bot_creates, [])

    def test_bot_lookup_http_400_proceeds_to_creation(self):
        fake = self.start_server(
            bot_exists=False,
            user_lookup_responses=[
                (400, {"result": "error", "msg": "No such user"}),
                (400, {"result": "error", "msg": "No such user"}),
            ],
        )
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)

        reply = self.enroll(api, dict(self.payload, name="Bob Jones"))
        self.assertEqual(reply["email"], self.bot_email)
        self.assertEqual(fake.bots[self.bot_email]["full_name"], "Bob Jones")

    def test_bot_creation_recovery_and_failure_branches(self):
        fake_400_missing = self.start_server(
            bot_exists=False,
            bot_create_response=(400, {"result": "error", "msg": "Rejected display name"}),
        )
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake_400_missing.port)
        with self.assertRaises(self.broker.EnrollmentError) as ctx:
            self.enroll(api)
        self.assertIn("Zulip bot creation failed (HTTP 400)", str(ctx.exception))
        self._assert_lock_is_free(self.lock_path)

        fake_400_recovers = self.start_server(
            bot_exists=False,
            bot_create_response=(400, {"result": "error", "msg": "Bot already exists"}),
            user_lookup_responses=[
                (404, {"result": "error", "msg": "No such user"}),
                (404, {"result": "error", "msg": "No such user"}),
            ],
        )
        fake_400_recovers._register_bot(self.bot_email, self.bot_key, "Bob Jones", user_id=42)
        fake_400_recovers.members = [
            m for m in fake_400_recovers.members if m["email"] != self.bot_email
        ]
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake_400_recovers.port)
        reply = self.enroll(api, dict(self.payload, name="Bob Jones"))
        self.assertEqual(reply["email"], self.bot_email)

        for label, post_lookup_status in (("post_lookup_404", 404), ("post_lookup_400", 400)):
            with self.subTest(case=label):
                fake_missing = self.start_server(
                    bot_exists=False,
                    bot_create_response=(200, {"result": "success", "api_key": self.bot_key}),
                    user_lookup_responses=[
                        (404, {"result": "error", "msg": "No such user"}),
                        (404, {"result": "error", "msg": "No such user"}),
                        (post_lookup_status, {"result": "error", "msg": "No such user"}),
                    ],
                )
                api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake_missing.port)
                with self.assertRaises(self.broker.EnrollmentError) as ctx:
                    self.enroll(api)
                self.assertIn(f"Zulip bot lookup failed (HTTP {post_lookup_status})", str(ctx.exception))
                self._assert_lock_is_free(self.lock_path)

        fake_200_error = self.start_server(
            bot_exists=False,
            bot_create_response=(200, {"result": "error", "msg": "Rejected"}),
        )
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake_200_error.port)
        with self.assertRaises(self.broker.EnrollmentError) as ctx:
            self.enroll(api)
        self.assertIn("Zulip bot creation failed (HTTP 200)", str(ctx.exception))
        self._assert_lock_is_free(self.lock_path)

        fake_500 = self.start_server(
            bot_exists=False,
            bot_create_response=(500, {"result": "error", "msg": "Server error"}),
        )
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake_500.port)
        with self.assertRaises(self.broker.EnrollmentError) as ctx:
            self.enroll(api)
        self.assertIn("Zulip bot creation failed (HTTP 500)", str(ctx.exception))
        self._assert_lock_is_free(self.lock_path)
        bot_lookups = [p for m, p, _, _, _ in fake_500.requests if m == "GET" and p.startswith("/api/v1/users/agent-")]
        self.assertEqual(len(bot_lookups), 2)

    def test_lock_held_across_critical_section_and_released_before_post_lookup(self):
        phases = []

        def on_request(method, path, auth, raw_body):
            with fake.lock:
                bot_lookups = sum(
                    1 for m, p, _, _, _ in fake.requests if m == "GET" and p.startswith("/api/v1/users/agent-")
                )
                bot_creates = sum(1 for m, p, _, _, _ in fake.requests if m == "POST" and p == "/api/v1/bots")
            if method == "GET" and path.startswith("/api/v1/users/agent-"):
                if bot_lookups == 0:
                    self.assertFalse(self.lock_path.exists())
                    phases.append("fast_lookup_unlocked")
                elif bot_creates == 0:
                    self._assert_lock_is_held(self.lock_path)
                    phases.append("recheck_locked")
                else:
                    self._assert_lock_is_free(self.lock_path)
                    phases.append("post_lookup_unlocked")
            elif method == "GET" and path == "/api/v1/users":
                self._assert_lock_is_held(self.lock_path)
                phases.append("users_locked")
            elif method == "POST" and path == "/api/v1/bots":
                self._assert_lock_is_held(self.lock_path)
                phases.append("create_locked")

        fake = self.start_server(bot_exists=False, on_request=on_request)
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)

        reply = self.enroll(api, dict(self.payload, name="Bob Jones"))
        self.assertEqual(reply["email"], self.bot_email)
        self.assertEqual(
            phases,
            [
                "fast_lookup_unlocked",
                "recheck_locked",
                "users_locked",
                "create_locked",
                "post_lookup_unlocked",
            ],
        )

    def test_sigalrm_interrupting_contended_lock_reports_timeout_not_lock_error(self):
        fake = self.start_server(bot_exists=False)
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)
        holder_fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(holder_fd, fcntl.LOCK_EX)
        previous_handler = signal.signal(signal.SIGALRM, self.broker._timeout)
        try:
            signal.setitimer(signal.ITIMER_REAL, 0.05)
            with self.assertRaisesRegex(self.broker.EnrollmentError, "Enrollment timed out"):
                self.enroll(api)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous_handler)
            os.close(holder_fd)
        self._assert_lock_is_free(self.lock_path)

    def test_existing_bot_reenrollment_skips_lock_and_subscribes_idempotently(self):
        fake = self.start_server(
            bot_exists=True,
            bot_full_name="Test Bot",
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
        missing_lock = Path(self.tmp.name) / "missing-dir" / "enroll.lock"

        reply = self.enroll(
            api,
            dict(self.payload, expected_email=self.bot_email),
            lock_path=missing_lock,
        )

        self.assertEqual(reply["email"], self.bot_email)
        users_lookups = [p for m, p, _, _, _ in fake.requests if m == "GET" and p == "/api/v1/users"]
        self.assertEqual(users_lookups, [])
        sub_requests = [
            (auth, body)
            for m, p, auth, _, body in fake.requests
            if m == "POST" and p == "/api/v1/users/me/subscriptions"
        ]
        self.assertEqual(len(sub_requests), 1)
        self.assertEqual(sub_requests[0][0], fake.bot_auth)
        form = urllib.parse.parse_qs(sub_requests[0][1])
        self.assertEqual(json.loads(form["subscriptions"][0]), [{"name": "general"}])

    def test_concurrent_different_sessions_with_same_name_serialize_via_lock(self):
        fake = self.start_server(
            bot_exists=False,
            on_request=self._make_fast_path_barrier_hook(users_delay=0.05),
        )
        other_payload = {
            "name": "Henry Faulkner",
            "capability": "fedcba9876543210" * 4,
            "target": {"environment": self.env, "site": "https://" + self.broker.HOST},
        }
        first_payload = dict(self.payload, name="Henry Faulkner")

        def run(payload):
            api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)
            return self.enroll(api, payload)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run, first_payload), pool.submit(run, other_payload)]
            successes = []
            errors = []
            for future in futures:
                try:
                    successes.append(future.result())
                except self.broker.EnrollmentError as exc:
                    errors.append(str(exc))

        self.assertEqual(len(successes), 1)
        self.assertEqual(len(errors), 1)
        self.assertIn("already in use", errors[0])
        bot_creates = [p for m, p, _, _, _ in fake.requests if m == "POST" and p == "/api/v1/bots"]
        self.assertEqual(len(bot_creates), 1)

    def test_concurrent_first_enrollment_for_same_session_does_not_self_collide(self):
        fake = self.start_server(
            bot_exists=False,
            on_request=self._make_fast_path_barrier_hook(),
        )
        payload = dict(self.payload, name="Josey Jackson")

        def run():
            api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)
            return self.enroll(api, payload)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            replies = [f.result() for f in (pool.submit(run), pool.submit(run))]

        self.assertEqual(replies[0], replies[1])
        self.assertEqual(fake.bots[self.bot_email]["full_name"], "Josey Jackson")
        bot_creates = [p for m, p, _, _, _ in fake.requests if m == "POST" and p == "/api/v1/bots"]
        self.assertEqual(len(bot_creates), 1)

    def test_lock_unavailable_inner_oserror_and_lock_release(self):
        fake = self.start_server(bot_exists=False)
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)

        missing_lock = Path(self.tmp.name) / "missing-dir" / "enroll.lock"
        with self.assertRaisesRegex(self.broker.EnrollmentError, "Enrollment lock unavailable"):
            self.enroll(api, lock_path=missing_lock)

        target = Path(self.tmp.name) / "real.lock"
        target.touch()
        symlink_lock = Path(self.tmp.name) / "link.lock"
        os.symlink(target, symlink_lock)
        with self.assertRaisesRegex(self.broker.EnrollmentError, "Enrollment lock unavailable"):
            self.enroll(api, lock_path=symlink_lock)

        class FailingUsersApi(self.broker.Zulip):
            def request(self, path, fields=None, *, method=None):
                if path == "users":
                    raise ConnectionResetError("socket reset")
                return super().request(path, fields, method=method)

        failing_api = FailingUsersApi(self.broker.ISSUER, self.issuer_key, fake.port)
        with self.assertRaises(ConnectionResetError):
            self.enroll(failing_api)
        self._assert_lock_is_free(self.lock_path)

    def test_missing_default_channel_fails_without_subscribing(self):
        fake = self.start_server(
            bot_exists=True,
            stream_status=400,
            stream_payload={"result": "error", "msg": "Invalid channel name 'general'"},
        )
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)

        with self.assertRaises(self.broker.EnrollmentError) as ctx:
            self.enroll(api)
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
                    self.enroll(api)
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
            self.enroll(api)
        self.assertIn("503", str(ctx.exception))
        self.assertTrue(fake.bot_exists)

        reply = self.enroll(api)
        self.assertEqual(reply["email"], self.bot_email)
        bot_creates = [p for m, p, _, _, _ in fake.requests if m == "POST" and p == "/api/v1/bots"]
        self.assertEqual(len(bot_creates), 1)

    def test_identity_mismatch_stops_before_lookup_or_subscribing(self):
        fake = self.start_server(bot_exists=True, bot_me_user_id=999)
        api = self.broker.Zulip(self.broker.ISSUER, self.issuer_key, fake.port)

        with self.assertRaises(self.broker.EnrollmentError) as ctx:
            self.enroll(api)
        self.assertIn("identity verification failed", str(ctx.exception))
        followups = [
            p for _, p, _, _, _ in fake.requests
            if p in ("/api/v1/get_stream_id?stream=general", "/api/v1/users/me/subscriptions")
        ]
        self.assertEqual(followups, [])


if __name__ == "__main__":
    unittest.main()
