import contextlib
import io
import json
import os
import tempfile
import unittest

os.environ["PK_FAKE"] = "1"
from pk import agent, config, gateway, ledger, remind  # noqa: E402

MON = __import__("datetime").date(2026, 12, 28)
REPO = "Ankith-m1006/promise-keeper"
ISSUES = f"/repos/{REPO}/issues"


class GithubInbox(unittest.TestCase):
    def setUp(self):
        ledger.HOME = tempfile.mkdtemp()
        gateway.SENT.clear()
        gateway.TABLES.clear()
        cfg = config.load()
        cfg["sources"]["sample"] = True
        cfg["notify"] = ["github"]
        cfg["github_inbox_repo"] = REPO
        config.save(cfg)

    def tearDown(self):
        gateway.TABLES.clear()

    def gh(self, method):
        return [s for s in gateway.SENT if s[0] == "github" and s[1] == method]

    def test_creates_issue_when_missing_and_comments_once_per_day(self):
        agent.scan(MON)
        text, sent = agent.morning(MON)
        self.assertEqual(sent, ["github"])
        posts = self.gh("POST")
        self.assertEqual([p[2] for p in posts], [ISSUES, f"{ISSUES}/1/comments"])
        self.assertEqual(posts[0][3]["title"], "Promise Keeper: today's list")
        body = posts[1][3]["body"]
        self.assertTrue(body.startswith("2026-12-28"))
        self.assertIn("review the PR tonight (was due 2026-12-27)", body)
        self.assertNotRegex(body, r"(^|[^\w])@\w")  # no @mentions
        self.assertEqual(config.load()["github_inbox_last"], "2026-12-28")
        # a second morning run on the same date posts nothing
        gateway.SENT.clear()
        _, sent = agent.morning(MON)
        self.assertEqual(sent, ["github (already sent today)"])
        self.assertEqual(self.gh("POST"), [])

    def test_reuses_open_issue(self):
        with open(os.path.join(gateway.FIX, "github.json")) as f:
            table = json.load(f)
        table[f"GET {ISSUES}"] = [{"number": 7, "title": "Some other issue"},
                                  {"number": 9, "title": "Promise Keeper: today's list"}]
        gateway.TABLES["github"] = table
        agent.scan(MON)
        agent.morning(MON)
        self.assertEqual([p[2] for p in self.gh("POST")], [f"{ISSUES}/9/comments"])

    def test_nothing_due_posts_nothing(self):
        text, sent = agent.morning(MON)  # empty ledger
        self.assertEqual(text, "No promises due today.")
        self.assertEqual(sent, [])
        self.assertEqual(self.gh("POST"), [])

    def test_missing_repo_is_clean_error_and_others_run(self):
        cfg = config.load()
        del cfg["github_inbox_repo"]
        cfg["notify"] = ["github", "pushover"]
        cfg["pushover_user"] = "u" * 30
        gateway.TABLES["pushover"] = {"POST /1/messages.json": {"status": 1, "request": "r1"}}
        config.save(cfg)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            sent = remind.notify("Today:\n- x", cfg, MON)
        self.assertEqual(sent, ["pushover"])
        self.assertIn("github_inbox_repo is not set", out.getvalue())
        self.assertEqual(self.gh("GET"), [])


if __name__ == "__main__":
    unittest.main()
