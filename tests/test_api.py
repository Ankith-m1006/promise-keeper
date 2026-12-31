import datetime as dt
import io
import json
import os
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
from pk import box, config, gateway, ledger, web  # noqa: E402
from pk import __main__ as cli  # noqa: E402

TOKEN = "test-token-123"


def fake_messages(payload):
    """Stands in for pk/screen.py (written elsewhere) so these tests check the API, not the screen reader.
    A block on the right half of the screen is a bubble I sent; on the left, one Ravi sent."""
    when = str(payload.get("captured_at") or payload.get("shared_at") or "2026-12-31")[:10]
    if "text" in payload:
        return [{"id": "share-1", "source": "share", "from": "me", "to": "Ravi Kumar", "date": when,
                 "subject": payload.get("app_label") or "", "text": payload["text"], "link": "", "mine": True}]
    out = []
    for i, b in enumerate(payload.get("blocks") or []):
        mine = b["left"] > payload.get("width", 1080) / 2
        out.append({"id": f"scr-{abs(hash(b['text'])) % 10**8}-{i}", "source": "screen",
                    "from": "me" if mine else "Ravi Kumar", "to": "Ravi Kumar" if mine else "me", "date": when,
                    "subject": payload.get("app_label") or "", "text": b["text"], "link": "", "mine": mine})
    return out


def capture(*texts, when="2026-12-31T10:00:00+05:30"):
    blocks = [{"text": t, "left": 600 if mine else 40, "top": 200 + 120 * i, "right": 1040 if mine else 500,
               "bottom": 300 + 120 * i} for i, (t, mine) in enumerate(texts)]
    return {"app": "com.whatsapp", "app_label": "WhatsApp", "width": 1080, "height": 2400, "captured_at": when,
            "blocks": blocks}


class Api(unittest.TestCase):
    def setUp(self):
        ledger.HOME = tempfile.mkdtemp()
        gateway.SENT.clear()
        box._folder_id = None
        cfg = config.load()
        cfg["app_token"] = TOKEN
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

    def call(self, method, path, body=None, token=TOKEN, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req) as r:
                code, ctype, text = r.status, r.headers["Content-Type"], r.read()
        except urllib.error.HTTPError as e:
            code, ctype, text = e.code, e.headers["Content-Type"], e.read()
        self.assertEqual(ctype, "application/json; charset=utf-8")
        return code, json.loads(text.decode("utf-8"))

    def test_401_without_or_with_wrong_token(self):
        for tok in (None, "nope"):
            code, body = self.call("GET", "/api/promises", token=tok)
            self.assertEqual(code, 401)
            self.assertIn("error", body)
        code, _ = self.call("POST", "/api/capture", capture(("I'll send you the deck by Monday", True)), token="x")
        self.assertEqual(code, 401)
        self.assertEqual(ledger.load(), [])
        code, _ = self.call("GET", "/api/nothing-here", token=None)
        self.assertEqual(code, 401)
        # no token on the Sprite at all: the API is shut
        cfg = config.load()
        cfg["app_token"] = ""
        config.save(cfg)
        code, body = self.call("GET", "/api/promises", token="")
        self.assertEqual(code, 401)
        self.assertIn("app-token", body["error"])

    def test_env_token_works(self):
        os.environ["PK_APP_TOKEN"] = "from-env"
        self.assertEqual(self.call("GET", "/api/promises", token="from-env")[0], 200)
        self.assertEqual(self.call("GET", "/api/promises")[0], 401)

    def test_capture_adds_then_dedups(self):
        shot = capture(("I'll send you the pitch deck by Monday", True), ("Thanks! I will pay invoice #114 by the 30th.", False),
                       ("ok see you", True))
        code, body = self.call("POST", "/api/capture", shot)
        self.assertEqual(code, 200)
        self.assertEqual(body["new"], 2)
        self.assertEqual(body["already_had"], 0)
        self.assertEqual(body["kept"], [])
        by = {p["direction"]: p for p in body["found"]}
        mine, theirs = by["mine"], by["to_me"]
        self.assertEqual(set(mine), {"id", "direction", "person", "who", "what", "quote", "due", "due_words", "due_time", "status",
                                     "source", "subject", "link", "sent", "app_label", "closed"})
        self.assertEqual(mine["person"], "Ravi Kumar")
        self.assertEqual(mine["who"], "Ravi Kumar")
        self.assertEqual(mine["what"], "send you the pitch deck by Monday")
        self.assertEqual(mine["due"], "2027-01-04")
        self.assertEqual(mine["status"], "open")
        self.assertEqual(mine["source"], "screen")
        self.assertEqual(mine["app_label"], "WhatsApp")
        self.assertEqual(theirs["due"], "2027-01-30")  # "the 30th" said on the 31st is next month's
        stored = ledger.load()
        self.assertEqual(len(stored), 2)
        self.assertTrue(all(p["app_label"] == "WhatsApp" and p["app"] == "com.whatsapp" for p in stored))
        # the same screen again (scrolled a bit: new block ids) adds nothing
        shot["blocks"] = shot["blocks"][::-1]
        code, again = self.call("POST", "/api/capture", shot)
        self.assertEqual((again["new"], again["already_had"]), (0, 2))
        self.assertEqual({p["id"] for p in again["found"]}, {mine["id"], theirs["id"]})
        self.assertEqual(len(ledger.load()), 2)
        # the page shows the app name as the card's tag
        self.assertIn("<span class=tag>WhatsApp</span>", web.page())

    def test_capture_closes_a_kept_promise(self):
        _, first = self.call("POST", "/api/capture", capture(("I'll send you the pitch deck by Monday", True)))
        pid = first["found"][0]["id"]
        _, body = self.call("POST", "/api/capture", capture(("As promised, here is the pitch deck.", True),
                                                             when="2027-01-02T09:00:00Z"))
        self.assertEqual(body["new"], 0)
        self.assertEqual([p["id"] for p in body["kept"]], [pid])
        self.assertEqual(body["kept"][0]["status"], "kept")
        self.assertEqual(body["kept"][0]["closed"], "2027-01-02")
        self.assertEqual(ledger.load()[0]["status"], "kept")

    def test_box_sync_and_box_error_never_fails(self):
        cfg = config.load()
        cfg["box"] = True
        config.save(cfg)
        code, body = self.call("POST", "/api/capture", capture(("I'll send you the pitch deck by Monday", True)))
        self.assertEqual(code, 200)
        self.assertNotIn("box_error", body)
        self.assertTrue(any(s[0] == "box" and s[1] == "POST" for s in gateway.SENT))
        with mock.patch.object(box, "sync", side_effect=RuntimeError("Box is down")), \
                mock.patch.object(sys, "stderr", io.StringIO()):
            code, body = self.call("POST", "/api/capture", capture(("We'll call you on Sunday evening.", True)))
        self.assertEqual(code, 200)
        self.assertEqual(body["new"], 1)
        self.assertEqual(body["box_error"], "Box is down")
        self.assertEqual(len(ledger.load()), 2)

    def test_text_share(self):
        code, body = self.call("POST", "/api/text", {"text": "Sure, I'll review the PR tonight.", "app": "com.slack",
                                                     "app_label": "Slack", "shared_at": "2026-12-31T08:00:00Z"})
        self.assertEqual(code, 200)
        self.assertEqual(body["new"], 1)
        p = body["found"][0]
        self.assertEqual((p["source"], p["app_label"], p["what"], p["due"]), ("share", "Slack", "review the PR tonight",
                                                                              "2026-12-31"))
        self.assertIn("<span class=tag>Slack</span>", web.page())
        self.assertEqual(self.call("POST", "/api/text", {"app": "com.slack"})[0], 400)

    def test_list(self):
        today = dt.date.today()
        old = (today - dt.timedelta(days=31)).isoformat()
        recent = (today - dt.timedelta(days=3)).isoformat()
        base = {"direction": "mine", "person": "Ravi", "quote": "q", "due": None, "due_words": None, "source": "screen",
                "subject": "", "link": "", "sent": old}
        ledger.save([dict(base, id="o1", what="open one", status="open"),
                     dict(base, id="k1", what="kept lately", status="kept", closed=recent),
                     dict(base, id="d1", what="done long ago", status="done", closed=old),
                     dict(base, id="x1", what="dropped", status="dropped", closed=recent),
                     dict(base, id="m1", what="to many", status="open", also=["Asha", "Ben"])])
        code, body = self.call("GET", "/api/promises")
        self.assertEqual(code, 200)
        self.assertEqual(body["today"], today.isoformat())
        self.assertEqual([p["id"] for p in body["promises"]], ["o1", "k1", "m1"])
        self.assertEqual(body["promises"][2]["who"], "Ravi and 2 others")

    def test_status_snooze_and_404(self):
        _, first = self.call("POST", "/api/capture", capture(("I'll send you the pitch deck by Monday", True)))
        pid = first["found"][0]["id"]
        code, body = self.call("POST", f"/api/promises/{pid}/status", {"status": "done"})
        self.assertEqual(code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["promise"]["status"], "done")
        self.assertEqual(body["promise"]["closed"], dt.date.today().isoformat())
        code, body = self.call("POST", f"/api/promises/{pid}/status", {"status": "open"})
        self.assertEqual(body["promise"]["status"], "open")
        self.assertEqual(self.call("POST", f"/api/promises/{pid}/status", {"status": "kept"})[0], 400)
        code, body = self.call("POST", f"/api/promises/{pid}/snooze", {"to": "tomorrow"})
        self.assertEqual(code, 200)
        self.assertEqual(body["promise"]["due"], (dt.date.today() + dt.timedelta(days=1)).isoformat())
        self.assertTrue(body["promise"]["due_words"].startswith("snoozed to "))
        self.assertEqual(ledger.load()[0]["snoozed_from"], "2027-01-04")
        code, body = self.call("POST", f"/api/promises/{pid}/snooze", {"to": "monday"})
        self.assertEqual(dt.date.fromisoformat(body["promise"]["due"]).weekday(), 0)
        self.assertEqual(self.call("POST", f"/api/promises/{pid}/snooze", {"to": "someday"})[0], 400)
        for route, b in (("status", {"status": "done"}), ("snooze", {"to": "tomorrow"})):
            code, body = self.call("POST", f"/api/promises/nope/{route}", b)
            self.assertEqual(code, 404)
            self.assertIn("error", body)
        self.assertEqual(self.call("GET", "/api/whatever")[0], 404)

    def test_413_over_2mb(self):
        big = b'{"blocks": [], "pad": "' + b"x" * (2 * 1024 * 1024) + b'"}'
        code, body = self.call("POST", "/api/capture", raw=big)
        self.assertEqual(code, 413)
        self.assertIn("error", body)
        # just under the limit is fine
        ok = b'{"blocks": [], "pad": "' + b"x" * (2 * 1024 * 1024 - 40) + b'"}'
        self.assertEqual(self.call("POST", "/api/capture", raw=ok)[0], 200)

    def test_400_bad_json(self):
        for raw in (b"{not json", b"[1, 2]", b"", "é".encode("latin-1")):
            code, body = self.call("POST", "/api/capture", raw=raw)
            self.assertEqual(code, 400, raw)
            self.assertIn("error", body)
        self.assertEqual(self.call("POST", "/api/capture", {"app": "x"})[0], 400)  # no blocks list
        self.assertEqual(self.call("POST", "/api/promises/a/status", raw=b"nope")[0], 400)

    def test_missing_screen_reader_is_503(self):
        with mock.patch.dict(sys.modules, {"pk.screen": None}):
            code, body = self.call("POST", "/api/capture", capture(("I'll send you the deck by Monday", True)))
        self.assertEqual(code, 503)
        self.assertIn("screen", body["error"])

    def test_page_and_its_auth_unchanged(self):
        with urllib.request.urlopen(self.base + "/") as r:
            self.assertEqual(r.status, 200)
            self.assertIn("text/html", r.headers["Content-Type"])
        with mock.patch.object(web, "TOKEN", "pagesecret"):
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(self.base + "/")
            self.assertEqual(e.exception.code, 403)
            # the app's Bearer token works on /api without the page token, and never gets the page cookie
            req = urllib.request.Request(self.base + "/api/promises", headers={"Authorization": f"Bearer {TOKEN}"})
            with urllib.request.urlopen(req) as r:
                self.assertEqual(r.status, 200)
                self.assertIsNone(r.headers.get("Set-Cookie"))
            # and the page token does not open the API
            self.assertEqual(self.call("GET", "/api/promises?t=pagesecret", token=None)[0], 401)


class AppTokenCommand(unittest.TestCase):
    def setUp(self):
        ledger.HOME = tempfile.mkdtemp()
        self.env = mock.patch.dict(os.environ, {})
        self.env.start()
        os.environ.pop("PK_APP_TOKEN", None)

    def tearDown(self):
        self.env.stop()

    def run_cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(["pk", "app-token", *args])
        return rc, buf.getvalue()

    def test_create_and_show(self):
        rc, text = self.run_cli("--show")
        self.assertEqual(rc, 1)
        rc, text = self.run_cli()
        tok = config.load()["app_token"]
        self.assertGreaterEqual(len(tok), 40)
        self.assertEqual(text.splitlines()[0], tok)
        rc, text = self.run_cli("--show")
        self.assertEqual(text.strip(), tok)
        self.run_cli()
        self.assertNotEqual(config.load()["app_token"], tok)  # running it again makes a fresh one


if __name__ == "__main__":
    unittest.main()
