import datetime as dt
import os
import tempfile
import unittest

os.environ["PK_FAKE"] = "1"
from pk import agent, config, gateway, github_kept, ledger, web  # noqa: E402

ME = "Ankith-m1006"
REPO = "acme/widgets"
ISSUE = f"/repos/{REPO}/issues/5"
NOW = dt.datetime(2026, 12, 31, 9, 0, tzinfo=dt.timezone.utc)


def promise(**kw):
    p = {"id": "p1", "direction": "mine", "person": "maria", "what": "fix this by Friday", "quote": "I'll fix this by Friday.",
         "due": "2026-12-25", "due_words": "by friday", "source": "github", "subject": f"{REPO}#5 Crash on save",
         "link": f"https://github.com/{REPO}/issues/5#issuecomment-111", "message_id": "gh111", "sent": "2026-12-22",
         "status": "open"}
    p.update(kw)
    return p


def pr(num=9, merged="2026-12-24T10:00:00Z", user=ME, body="Fixes #5", created="2026-12-23T08:00:00Z"):
    return {"number": num, "user": {"login": user}, "title": "Save without crashing", "body": body,
            "created_at": created, "repository_url": f"https://api.github.com/repos/{REPO}",
            "html_url": f"https://github.com/{REPO}/pull/{num}", "pull_request": {"merged_at": merged}}


def xref(p):
    return {"event": "cross-referenced", "source": {"type": "issue", "issue": p}}


def open_issue():
    return {"number": 5, "state": "open", "html_url": f"https://github.com/{REPO}/issues/5"}


class KeptOnGithub(unittest.TestCase):
    def setUp(self):
        ledger.HOME = tempfile.mkdtemp()
        gateway.SENT.clear()
        gateway.TABLES.clear()

    def tearDown(self):
        gateway.TABLES.clear()

    def table(self, timeline=None, issue=None, **extra):
        t = {"GET /user": {"login": ME}, f"GET {ISSUE}": issue or open_issue(),
             f"GET {ISSUE}/timeline": timeline if timeline is not None else []}
        t.update(extra)
        gateway.TABLES["github"] = t

    def calls(self, path):
        return [s for s in gateway.SENT if s[0] == "github" and s[2] == path]

    def test_merged_referencing_pr_means_kept(self):
        self.table(timeline=[{"event": "commented"}, xref(pr())])
        items = [promise()]
        kept, errors = github_kept.check(items, NOW)
        self.assertEqual(errors, {})
        self.assertEqual(kept, items)
        p = items[0]
        self.assertEqual(p["status"], "kept")
        self.assertEqual(p["closed"], "2026-12-24")
        self.assertEqual(p["kept_by"], {"why": "PR #9 merged", "link": f"https://github.com/{REPO}/pull/9"})
        self.assertEqual(p["gh_checked"], "2026-12-31T09:00:00Z")

    def test_unmerged_pr_means_not_kept(self):
        self.table(timeline=[xref(pr(merged=None))])
        items = [promise()]
        self.assertEqual(github_kept.check(items, NOW)[0], [])
        self.assertEqual(items[0]["status"], "open")
        self.assertNotIn("kept_by", items[0])
        self.assertEqual(items[0]["gh_checked"], "2026-12-31T09:00:00Z")  # checked, just not kept

    def test_pr_that_does_not_close_x_or_is_not_mine_or_is_older_is_not_kept(self):
        for bad in (pr(body="Related to #5"), pr(body="Fixes #50"), pr(user="someone-else"),
                    pr(created="2026-12-20T08:00:00Z")):
            self.table(timeline=[xref(bad)])
            items = [promise()]
            github_kept.check(items, NOW)
            self.assertEqual(items[0]["status"], "open", bad)

    def test_link_to_x_counts(self):
        self.table(timeline=[xref(pr(body=f"See https://github.com/{REPO}/issues/5 for the crash"))])
        items = [promise()]
        github_kept.check(items, NOW)
        self.assertEqual(items[0]["status"], "kept")

    def test_closed_by_someone_else_means_not_kept(self):
        self.table(issue={"number": 5, "state": "closed", "state_reason": "completed", "closed_at": "2026-12-26T10:00:00Z",
                          "closed_by": {"login": "maria"}, "html_url": f"https://github.com/{REPO}/issues/5"})
        items = [promise()]
        self.assertEqual(github_kept.check(items, NOW)[0], [])
        self.assertEqual(items[0]["status"], "open")

    def test_closed_as_completed_by_me_means_kept(self):
        self.table(issue={"number": 5, "state": "closed", "state_reason": "completed", "closed_at": "2026-12-26T10:00:00Z",
                          "closed_by": {"login": ME}, "html_url": f"https://github.com/{REPO}/issues/5"})
        items = [promise()]
        github_kept.check(items, NOW)
        p = items[0]
        self.assertEqual((p["status"], p["closed"]), ("kept", "2026-12-26"))
        self.assertEqual(p["kept_by"], {"why": "issue closed as completed", "link": f"https://github.com/{REPO}/issues/5"})

    def test_closed_by_me_as_not_planned_or_before_the_promise_is_not_kept(self):
        for reason, when in (("not_planned", "2026-12-26T10:00:00Z"), ("completed", "2026-12-20T10:00:00Z")):
            self.table(issue={"number": 5, "state": "closed", "state_reason": reason, "closed_at": when,
                              "closed_by": {"login": ME}})
            items = [promise()]
            github_kept.check(items, NOW)
            self.assertEqual(items[0]["status"], "open", reason)

    def test_search_fallback_when_timeline_is_not_usable(self):
        self.table(timeline={"message": "Not Found"}, **{"GET /search/issues": {"items": [pr(num=12)]}})
        items = [promise()]
        github_kept.check(items, NOW)
        self.assertEqual(items[0]["kept_by"]["why"], "PR #12 merged")
        self.assertEqual(len(self.calls("/search/issues")), 1)

    def test_six_hour_cache(self):
        self.table()
        items = [promise()]
        github_kept.check(items, NOW)
        self.assertEqual(len(self.calls(ISSUE)), 1)
        github_kept.check(items, NOW + dt.timedelta(hours=5, minutes=59))
        self.assertEqual(len(self.calls(ISSUE)), 1)  # cached: GitHub not asked again
        self.assertEqual(items[0]["gh_checked"], "2026-12-31T09:00:00Z")
        github_kept.check(items, NOW + dt.timedelta(hours=6))
        self.assertEqual(len(self.calls(ISSUE)), 2)
        self.assertEqual(items[0]["gh_checked"], "2026-12-31T15:00:00Z")

    def test_grouped_promise_is_checked_once(self):
        self.table(timeline=[xref(pr())])
        items = [promise(also=[f"user{i}" for i in range(28)])]
        github_kept.check(items, NOW)
        self.assertEqual(items[0]["status"], "kept")
        self.assertEqual(len(self.calls(f"{ISSUE}/timeline")), 1)

    def test_only_open_github_promises_i_made(self):
        self.table(timeline=[xref(pr())])
        items = [promise(id="a", source="gmail"), promise(id="b", status="done"), promise(id="c", direction="to_me")]
        self.assertEqual(github_kept.check(items, NOW), ([], {}))
        self.assertEqual(gateway.SENT, [])

    def test_link_and_subject_disagree_means_not_checked(self):
        self.table(timeline=[xref(pr())])
        items = [promise(subject="acme/other#5 Something")]
        github_kept.check(items, NOW)
        self.assertEqual(items[0]["status"], "open")

    def test_scan_runs_it_and_page_shows_the_evidence(self):
        self.table(timeline=[xref(pr())], **{"GET /search/issues": {"items": []}})
        ledger.save([promise()])
        cfg = config.load()
        cfg["sources"]["github"] = True
        config.save(cfg)
        _, errors = agent.scan(dt.date(2026, 12, 31), NOW)
        self.assertEqual(errors, {})
        self.assertEqual(ledger.load()[0]["status"], "kept")
        html = web.page()
        self.assertIn(f"href='https://github.com/{REPO}/pull/9'", html)
        self.assertIn("PR #9 merged", html)

    def test_scan_skips_it_when_github_is_off(self):
        self.table(timeline=[xref(pr())])
        ledger.save([promise()])
        agent.scan(dt.date(2026, 12, 31), NOW)
        self.assertEqual(ledger.load()[0]["status"], "open")
        self.assertEqual(gateway.SENT, [])


if __name__ == "__main__":
    unittest.main()
