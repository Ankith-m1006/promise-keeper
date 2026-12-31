import io
import json
import os
import re
import stat
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
from unittest import mock

os.environ["PK_FAKE"] = "1"
import pk  # noqa: E402
from pk import box, config, gateway, github_kept, ledger, users, web  # noqa: E402
from pk import __main__ as cli  # noqa: E402
from tests.test_api import capture, fake_messages  # noqa: E402

OWNER = "owner-token-456"
DECK = ("I'll send you the pitch deck by Monday", True)


def _read(path):
    with open(path) as f:
        return f.read()


class Users(unittest.TestCase):
    def setUp(self):
        ledger.HOME = tempfile.mkdtemp()
        gateway.SENT.clear()
        box._folder_id = None
        users._recent.clear()
        cfg = config.load()
        cfg["app_token"] = OWNER
        config.save(cfg)
        stub = types.ModuleType("pk.screen")
        stub.messages = fake_messages
        self.patches = [mock.patch.dict(sys.modules, {"pk.screen": stub}), mock.patch.object(pk, "screen", stub, create=True),
                        mock.patch.dict(os.environ, {}), mock.patch.object(web, "TOKEN", "")]
        for p in self.patches:
            p.start()
        os.environ.pop("PK_APP_TOKEN", None)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), web.H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for p in reversed(self.patches):
            p.stop()

    def call(self, method, path, body=None, token=None, ip=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        if ip:
            req.add_header("X-Forwarded-For", f"{ip}, 10.0.0.1")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req) as r:
                code, ctype, text = r.status, r.headers["Content-Type"], r.read()
        except urllib.error.HTTPError as e:
            code, ctype, text = e.code, e.headers["Content-Type"], e.read()
        self.assertEqual(ctype, "application/json; charset=utf-8")
        return code, json.loads(text.decode("utf-8"))

    def register(self, ip="203.0.113.7"):
        code, body = self.call("POST", "/api/register", {"device": "android", "app_version": "1.1.0"}, ip=ip)
        self.assertEqual(code, 201, body)
        return body["token"], body["user"]

    def test_register_gives_a_token_and_stores_only_its_hash(self):
        tok, uid = self.register()
        self.assertRegex(uid, r"^u_[0-9a-f]{12}$")
        self.assertGreaterEqual(len(tok), 40)
        f = os.path.join(ledger.HOME, "users.json")
        self.assertEqual(stat.S_IMODE(os.stat(f).st_mode), 0o600)
        raw = _read(f)
        self.assertNotIn(tok, raw)
        data = json.loads(raw)
        self.assertEqual(list(data), [users.digest(tok)])
        self.assertEqual(set(data[users.digest(tok)]), {"id", "created", "device", "app_version", "last_seen"})
        self.assertEqual(data[users.digest(tok)]["device"], "android")
        self.assertEqual(data[users.digest(tok)]["app_version"], "1.1.0")
        # the new token works at once, and an empty body is fine too
        self.assertEqual(self.call("GET", "/api/promises", token=tok)[0], 200)
        code, body = self.call("POST", "/api/register", ip="198.51.100.1")
        self.assertEqual(code, 201)
        self.assertNotEqual(body["token"], tok)
        self.assertNotEqual(body["user"], uid)
        self.assertEqual(self.call("GET", "/api/register")[0], 401)  # only POST is open

    def test_two_users_cannot_see_each_other(self):
        a, uid_a = self.register()
        b, uid_b = self.register()
        code, body = self.call("POST", "/api/capture", capture(DECK), token=a)
        self.assertEqual((code, body["new"]), (200, 1))
        pid = body["found"][0]["id"]
        self.assertEqual(len(self.call("GET", "/api/promises", token=a)[1]["promises"]), 1)
        self.assertEqual(self.call("GET", "/api/promises", token=b)[1]["promises"], [])
        # b can't change a's promise, even knowing its id
        self.assertEqual(self.call("POST", f"/api/promises/{pid}/status", {"status": "done"}, token=b)[0], 404)
        self.assertEqual(self.call("POST", f"/api/promises/{pid}/snooze", {"to": "tomorrow"}, token=b)[0], 404)
        # b capturing the same words gets its own new promise, not "already had"
        code, body = self.call("POST", "/api/capture", capture(DECK), token=b)
        self.assertEqual((body["new"], body["already_had"]), (1, 0))
        code, body = self.call("POST", "/api/text", {"text": "Sure, I'll review the PR tonight.", "app_label": "Slack"}, token=b)
        self.assertEqual(body["new"], 1)
        self.assertEqual(len(ledger.load(users.home_of(uid_a))), 1)
        self.assertEqual(len(ledger.load(users.home_of(uid_b))), 2)
        self.assertEqual(self.call("GET", "/api/me", token=a)[1]["promises"], 1)
        self.assertEqual(stat.S_IMODE(os.stat(users.home_of(uid_a)).st_mode), 0o700)
        self.assertEqual(ledger.load(), [])  # the owner's ledger got none of it

    def test_user_cannot_touch_owner_ledger_or_config(self):
        _, body = self.call("POST", "/api/capture", capture(DECK), token=OWNER)
        owner_pid = body["found"][0]["id"]
        before_ledger = _read(os.path.join(ledger.HOME, "promises.json"))
        cfg_file = os.path.join(ledger.HOME, "config.json")
        before_cfg = _read(cfg_file)
        tok, _ = self.register()
        self.assertEqual(self.call("GET", "/api/promises", token=tok)[1]["promises"], [])
        self.assertEqual(self.call("POST", f"/api/promises/{owner_pid}/status", {"status": "dropped"}, token=tok)[0], 404)
        self.assertEqual(self.call("POST", f"/api/promises/{owner_pid}/snooze", {"to": "monday"}, token=tok)[0], 404)
        self.call("POST", "/api/capture", capture(("As promised, here is the pitch deck.", True), when="2027-01-02T09:00:00Z"),
                  token=tok)  # would close the owner's promise as kept if it reached the owner's ledger
        self.assertEqual(_read(os.path.join(ledger.HOME, "promises.json")), before_ledger)
        self.assertEqual(_read(cfg_file), before_cfg)
        self.assertEqual(ledger.load()[0]["status"], "open")
        with self.assertRaises(ValueError):
            users.home_of("../..")  # a user id can never point outside users/

    def test_no_box_or_github_for_users(self):
        cfg = config.load()
        cfg["box"] = True
        cfg["sources"]["github"] = True
        config.save(cfg)
        boom = AssertionError("a phone user's request reached a connector")
        tok, _ = self.register()
        with mock.patch.object(box, "sync", side_effect=boom), mock.patch.object(github_kept, "check", side_effect=boom), \
                mock.patch.object(gateway, "request", side_effect=boom):
            code, body = self.call("POST", "/api/capture", capture(DECK), token=tok)
            self.assertEqual(code, 200)
            self.assertNotIn("box_error", body)
            pid = body["found"][0]["id"]
            code, body = self.call("POST", "/api/capture", capture(("As promised, here is the pitch deck.", True),
                                                                   when="2027-01-02T09:00:00Z"), token=tok)
            self.assertEqual([p["id"] for p in body["kept"]], [pid])
            self.assertEqual(self.call("POST", "/api/text", {"text": "I'll call you on Sunday."}, token=tok)[0], 200)
            self.assertEqual(self.call("POST", f"/api/promises/{pid}/status", {"status": "done"}, token=tok)[0], 200)
            self.assertEqual(self.call("POST", f"/api/promises/{pid}/snooze", {"to": "tomorrow"}, token=tok)[0], 200)
            self.assertEqual(self.call("GET", "/api/promises", token=tok)[0], 200)
        self.assertEqual(gateway.SENT, [])

    def test_owner_works_as_before(self):
        cfg = config.load()
        cfg["box"] = True
        config.save(cfg)
        self.register()
        code, body = self.call("POST", "/api/capture", capture(DECK), token=OWNER)
        self.assertEqual((code, body["new"]), (200, 1))
        self.assertTrue(any(s[0] == "box" and s[1] == "POST" for s in gateway.SENT))
        self.assertEqual(len(ledger.load()), 1)
        code, me = self.call("GET", "/api/me", token=OWNER)
        self.assertEqual(me, {"user": "owner", "created": None, "promises": 1, "owner": True})
        os.environ["PK_APP_TOKEN"] = "from-env"
        self.assertEqual(self.call("GET", "/api/me", token="from-env")[1]["owner"], True)
        self.assertEqual(self.call("GET", "/api/promises", token=OWNER)[0], 401)

    def test_me_for_a_user(self):
        tok, uid = self.register()
        self.call("POST", "/api/capture", capture(DECK), token=tok)
        code, me = self.call("GET", "/api/me", token=tok)
        self.assertEqual(code, 200)
        self.assertEqual(set(me), {"user", "created", "promises", "owner"})
        self.assertEqual((me["user"], me["promises"], me["owner"]), (uid, 1, False))
        self.assertRegex(me["created"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_last_seen_at_most_once_a_minute(self):
        tok, _ = users.register("1.2.3.4")
        key = users.digest(tok)
        data = users.load()
        data[key]["last_seen"] = "2026-01-01T00:00:00Z"
        users._save(data)
        users.lookup(tok)
        fresh = users.load()[key]["last_seen"]
        self.assertNotEqual(fresh, "2026-01-01T00:00:00Z")
        with mock.patch.object(users, "_save", side_effect=AssertionError("wrote again within a minute")):
            users.lookup(tok)
        self.assertIsNone(users.lookup("not-a-token"))

    def test_per_ip_limit_is_429(self):
        for _ in range(10):
            self.register(ip="203.0.113.9")
        code, body = self.call("POST", "/api/register", {"device": "android"}, ip="203.0.113.9")
        self.assertEqual(code, 429)
        self.assertEqual(body, {"error": "Too many new accounts from this network. Try again later."})
        self.register(ip="203.0.113.10")  # another network is not blocked
        self.assertEqual(len(users.load()), 11)
        # the limit can be set in config, and the peer address counts when there is no X-Forwarded-For
        cfg = config.load()
        cfg["register_per_hour"] = 1
        config.save(cfg)
        self.assertEqual(self.call("POST", "/api/register", {})[0], 201)
        self.assertEqual(self.call("POST", "/api/register", {})[0], 429)

    def test_total_cap_is_503(self):
        cfg = config.load()
        cfg["max_users"] = 2
        config.save(cfg)
        self.register(ip="192.0.2.1")
        self.register(ip="192.0.2.2")
        code, body = self.call("POST", "/api/register", {"device": "android"}, ip="192.0.2.3")
        self.assertEqual(code, 503)
        self.assertEqual(body, {"error": "This server is full."})
        self.assertEqual(len(users.load()), 2)

    def test_delete_me(self):
        tok, uid = self.register()
        other, other_id = self.register()
        self.call("POST", "/api/capture", capture(DECK), token=tok)
        self.call("POST", "/api/capture", capture(DECK), token=other)
        home = users.home_of(uid)
        self.assertTrue(os.path.isfile(os.path.join(home, "promises.json")))
        code, body = self.call("DELETE", "/api/me", token=tok)
        self.assertEqual((code, body), (200, {"deleted": True}))
        self.assertFalse(os.path.exists(home))
        self.assertNotIn(users.digest(tok), users.load())
        self.assertEqual(self.call("GET", "/api/promises", token=tok)[0], 401)
        self.assertEqual(self.call("DELETE", "/api/me", token=tok)[0], 401)
        # the other user and the owner are untouched; the owner can't delete itself
        self.assertEqual(len(self.call("GET", "/api/promises", token=other)[1]["promises"]), 1)
        code, body = self.call("DELETE", "/api/me", token=OWNER)
        self.assertEqual(code, 403)
        self.assertIn("error", body)
        self.assertTrue(os.path.isfile(os.path.join(ledger.HOME, "config.json")))
        # a save racing the delete never brings the folder back
        with self.assertRaises(users.Gone):
            users.Store(home, owner=False, user={"id": uid}).save([])
        self.assertFalse(os.path.exists(home))

    def test_users_cli(self):
        tok, uid = self.register()
        tok2, uid2 = self.register()
        self.call("POST", "/api/capture", capture(DECK), token=tok)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(["pk", "users"])
        text = buf.getvalue()
        self.assertEqual(rc, None)
        self.assertNotIn(tok, text)
        self.assertNotIn(tok2, text)
        self.assertNotIn(users.digest(tok), text)
        line = next(ln for ln in text.splitlines() if ln.startswith(uid))
        self.assertIn("1 promise(s)", line)
        self.assertIn("last seen", line)
        self.assertIn("2 user(s).", text)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["pk", "users", "--delete", uid]), 0)
        self.assertIn(f"deleted {uid}", out.getvalue())
        self.assertFalse(os.path.exists(users.home_of(uid)))
        self.assertEqual(self.call("GET", "/api/promises", token=tok)[0], 401)
        self.assertEqual(self.call("GET", "/api/promises", token=tok2)[0], 200)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["pk", "users", "--delete", uid]), 1)
            self.assertEqual(cli.main(["pk", "users", "--delete", "../x"]), 1)
            self.assertEqual(cli.main(["pk", "users", "--delete"]), 1)
        self.assertTrue(re.match(r"^u_[0-9a-f]{12}$", uid2))



class DamagedRegistryTest(unittest.TestCase):
    def test_damaged_file_is_never_overwritten(self):
        import tempfile
        from unittest import mock
        from pk import ledger, users
        with tempfile.TemporaryDirectory() as home, mock.patch.object(ledger, "HOME", home):
            path = os.path.join(home, "users.json")
            with open(path, "w") as f:
                f.write('{"half": ')
            with self.assertRaises(ValueError):
                users.register("198.51.100.7")
            with open(path) as f:
                self.assertEqual(f.read(), '{"half": ')

