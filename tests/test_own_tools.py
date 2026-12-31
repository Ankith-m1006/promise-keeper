"""pk/tools/promises.py, github.py and box.py, and the agent's commands in the terminal."""
import datetime as dt
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

os.environ["PK_FAKE"] = "1"
from pk import __main__ as cli  # noqa: E402
from pk import act, box, brain, gateway, ledger, tools  # noqa: E402

T = tools.load_all()


class Tools(unittest.TestCase):
    def setUp(self):
        ledger.HOME = tempfile.mkdtemp()
        box._folder_id = None
        self.t = {}
        for p in (mock.patch.dict(gateway.TABLES, {"github": self.t, "box": self.t}, clear=True),
                  mock.patch.dict(gateway._BASES, {"github": "http://x"}, clear=True), mock.patch.dict(gateway._DOWN, {}, clear=True)):
            p.start()
            self.addCleanup(p.stop)
        gateway.SENT.clear()

    def test_promise_list(self):
        day = (dt.date.today() + dt.timedelta(days=3)).isoformat()
        r = T["promise_add"].run({"person": "Ravi", "what": "send the deck", "due": day})
        self.assertFalse(T["promise_add"].run({"person": "ravi", "what": "Send the deck"})["added"])
        self.assertEqual(T["promises_list"].run({"about": "ravi deck"})["count"], 1)
        self.assertEqual(T["promises_list"].run({"which": "late"})["count"], 0)
        self.assertEqual(T["promise_read"].run({"id": r["id"]})["what"], "send the deck")
        later = (dt.date.today() + dt.timedelta(days=20)).isoformat()
        self.assertEqual(T["promise_snooze"].run({"id": r["id"], "to": later})["due"], later)
        self.assertEqual(T["promises_list"].run({"which": "week"})["count"], 0)
        T["promise_kept"].run({"id": r["id"], "evidence": "javascript:alert(1)"})
        p, = ledger.load()
        self.assertEqual((p["status"], p["kept_link"], p["kept_by"]["link"]), ("kept", "", ""))  # only a real link is a link
        for name, args in (("promise_kept", {"id": r["id"], "evidence": "x"}), ("promise_read", {"id": "no"}),
                           ("promise_add", {"person": "a", "what": "b", "due": "soon"})):
            with self.assertRaises(ValueError):
                T[name].run(args)

    def test_github(self):
        self.t.update({"GET /user": {"login": "me"}, "GET /search/issues": {"total_count": 1, "items": [
            {"repository_url": "https://api.github.com/repos/a/b", "number": 3, "title": "T", "state": "open"}]},
            "POST /repos/a/b/issues": {"html_url": "https://github.com/a/b/issues/4", "number": 4},
            "PATCH /repos/a/b/issues/3": {"html_url": "https://github.com/a/b/issues/3", "state": "closed"}})
        self.assertEqual(T["github_search_mine"].run({"query": "is:open"})["items"][0]["repo"], "a/b")
        self.assertEqual(T["github_create_issue"].run({"repo": "a/b", "title": "T"})["number"], 4)
        T["github_close_issue"].run({"repo": "a/b", "number": "#3"})
        self.assertEqual(gateway.SENT[-1][3], {"state": "closed", "state_reason": "completed"})
        n = len(gateway.SENT)
        for repo, num in (("a/b/../../user", "1"), ("../x", "1"), ("a", "1"), ("a/b", "1/comments"), ("a/b?x", "1")):
            with self.assertRaises(ValueError):
                T["github_comment"].run({"repo": repo, "number": num, "text": "x"})
            with self.assertRaises(ValueError):
                T["github_comment"].preview({"repo": repo, "number": num, "text": "x"})
        self.assertEqual(len(gateway.SENT), n)

    def test_github_reads_the_latest_comments(self):
        self.t.update({"GET /repos/a/b/issues/1": {"title": "T", "comments": 250},
                       "GET /repos/a/b/issues/1/comments": [{"body": f"c{i}"} for i in range(50)]})
        r = T["github_read"].run({"repo": "a/b", "number": "1"})
        self.assertEqual((len(r["comments"]), r["comments"][-1]["text"], r["comments_in_total"]), (30, "c49", 250))

    def test_box(self):
        self.t.update({"GET /2.0/search": {"entries": [{"id": "5", "type": "file", "name": "plan.md"}]},
                       "GET /2.0/files/5": {"name": "plan.md", "size": 10}, "GET /2.0/files/5/content": b"Ship it",
                       "GET /2.0/folders/0/items": {"entries": [{"id": "9", "type": "folder", "name": box.FOLDER}]},
                       "GET /2.0/folders/9/items": {"entries": []}, "POST /upload/files/content": {"entries": [{"id": "77"}]},
                       "PUT /2.0/files/5": {"shared_link": {"url": "https://app.box.com/s/x"}}})
        self.assertEqual(T["box_search"].run({"query": "plan"})["files"][0]["link"], "https://app.box.com/file/5")
        self.assertEqual(T["box_list"].run({})["files"][0]["id"], "9")
        self.assertEqual(T["box_read"].run({"file_id": "5"})["text"], "Ship it")
        self.assertEqual({s[1] for s in gateway.SENT}, {"GET"})  # looking creates nothing
        self.assertIn("'plan.md'", T["box_share"].preview({"file_id": "5"}))
        self.assertIn("anyone", T["box_share"].preview({"file_id": "5"}))
        self.assertEqual(T["box_share"].run({"file_id": "5"})["link"], "https://app.box.com/s/x")
        self.assertEqual(T["box_save"].run({"name": "a.md", "text": "hi"})["link"], "https://app.box.com/file/77")
        self.t["GET /2.0/files/5/content"] = b"\xff\xfe\x00"
        for name, args in (("box_read", {"file_id": "5"}), ("box_read", {"file_id": "5/../6"}),
                           ("box_save", {"name": 'a"\r\nX: y', "text": "x"}), ("box_share", {"file_id": "5", "access": "world"})):
            with self.assertRaises(ValueError):
                T[name].run(args)

    def run_cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["pk"] + list(args))
        return code, out.getvalue()

    def test_terminal(self):
        self.assertEqual(self.run_cli("ask-agent", "hi")[0], 1)  # no model
        self.assertIn("No AI model", self.run_cli("ask-agent", "hi")[1])
        gateway._BASES["gemini"] = "http://x"
        gateway._DOWN.clear()
        self.t["POST /repos/a/b/issues/1/comments"] = {"html_url": "https://github.com/a/b/issues/1#c"}
        steps = [[{"name": "github_comment", "args": {"repo": "a/b", "number": "1", "text": "hi \x1b[2J"}, "id": "1"}]]
        with mock.patch.object(brain, "chat", lambda *a: {"text": "" if steps else "Ready.", "calls": steps.pop() if steps else []}):
            code, out = self.run_cli("ask-agent", "say", "hi", "on", "a/b", "1")
        self.assertEqual(code, 0)
        self.assertIn("Ready.", out)
        self.assertNotIn("\x1b", out)
        aid = act.actions()[0]["id"]
        self.assertIn(aid, self.run_cli("actions")[1])
        self.assertIn("done", self.run_cli("approve", aid)[1])
        self.assertEqual(self.run_cli("approve", aid)[0], 1)
        self.assertEqual(self.run_cli("work", "nope")[0], 1)
        self.assertEqual(self.run_cli("work")[0], 1)
        self.assertEqual(len([s for s in gateway.SENT if s[1] == "POST"]), 1)
