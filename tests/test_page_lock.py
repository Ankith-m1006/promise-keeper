import os, threading, unittest, urllib.request, urllib.error
from http.server import ThreadingHTTPServer


def get(port, path, cookie=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"Cookie": cookie} if cookie else {})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.headers.get("Set-Cookie")
    except urllib.error.HTTPError as e:
        return e.code, None


class PageLockTest(unittest.TestCase):
    def serve(self):
        from pk import web
        srv = ThreadingHTTPServer(("127.0.0.1", 0), web.H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        return srv.server_address[1]

    def test_token_locks_page_and_calendar(self):
        from pk import web
        old = web.TOKEN
        web.TOKEN = "s3cret-token"
        self.addCleanup(setattr, web, "TOKEN", old)
        port = self.serve()
        self.assertEqual(get(port, "/")[0], 403)
        self.assertEqual(get(port, "/ics")[0], 403)
        self.assertEqual(get(port, "/?t=wrong")[0], 403)
        code, setc = get(port, "/?t=s3cret-token")
        self.assertEqual(code, 200)
        self.assertIn("pk=s3cret-token", setc)
        self.assertEqual(get(port, "/", cookie="other=1; pk=s3cret-token")[0], 200)

    def test_public_without_token_refuses(self):
        from pk import web
        old = web.TOKEN
        web.TOKEN = ""
        os.environ["PK_PUBLIC"] = "1"
        self.addCleanup(setattr, web, "TOKEN", old)
        self.addCleanup(os.environ.pop, "PK_PUBLIC", None)
        port = self.serve()
        self.assertEqual(get(port, "/")[0], 403)
