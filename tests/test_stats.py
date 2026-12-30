import contextlib
import datetime as dt
import io
import os
import tempfile
import unittest

os.environ["PK_FAKE"] = "1"
from pk import __main__ as cli, agent, config, gateway, ledger, stats, web  # noqa: E402

THU = dt.date(2026, 12, 31)
MON = dt.date(2026, 12, 28)
REPO = "Ankith-m1006/promise-keeper"


def P(pid, direction, status, due=None, closed=None, sent="2026-12-28", person="Ravi", what=None, also=None):
    p = {"id": pid, "direction": direction, "status": status, "due": due, "closed": closed, "sent": sent,
         "person": person, "what": what or f"thing {pid}", "quote": "", "source": "sample"}
    if also:
        p["also"] = also
    return p


def mixed():
    return [
        P("1", "mine", "kept", due="2026-12-28", closed="2026-12-27"),  # on time
        P("2", "mine", "done", due="2026-12-28", closed="2026-12-30"),  # kept, late
        P("3", "mine", "kept", closed="2026-12-29"),  # kept, no date
        P("4", "mine", "dropped", due="2026-12-29", closed="2026-12-30"),
        P("5", "mine", "open", due="2026-12-29", what="review the PR"),  # late
        P("6", "mine", "open", due="2027-01-03", what="call mum"),  # not due yet
        P("7", "to_me", "kept", due="2026-12-30", closed="2026-12-30", person="Priya"),  # on time
        P("8", "to_me", "open", due="2026-12-30", person="Landlord", what="send the plumber"),  # late
    ]


class Score(unittest.TestCase):
    def test_empty_ledger(self):
        sc = stats.score([], THU)
        self.assertEqual(sc["line"], "No promises yet.")
        self.assertEqual(sc["mine"]["total"], 0)
        self.assertEqual(web.score_strip([], THU), "")

    def test_mixed_outcomes(self):
        sc = stats.score(mixed(), THU)
        m, t = sc["mine"], sc["theirs"]
        self.assertEqual((m["kept"], m["open"], m["late"], m["dropped"]), (3, 1, 1, 1))
        self.assertEqual((m["on_time"], m["kept_late"], m["scored"], m["total"]), (1, 1, 5, 6))
        self.assertEqual((t["kept"], t["late"], t["on_time"], t["scored"]), (1, 1, 1, 2))
        self.assertEqual(sc["line"], "You kept 3 of 5 promises (1 on time), 1 not due yet. "
                                     "Others kept 1 of 2 promises made to you (1 on time).")
        self.assertIn("Kept 3 of 5 · 1 on time · others kept 1 of 2", web.score_strip(mixed(), THU))

    def test_grouped_promise_counts_once(self):
        p = P("g", "mine", "kept", due="2026-12-30", closed="2026-12-29",
              also=[f"person{i}" for i in range(28)])
        sc = stats.score([p], THU)
        self.assertEqual((sc["mine"]["total"], sc["mine"]["kept"], sc["mine"]["on_time"]), (1, 1, 1))
        self.assertEqual(sc["line"], "You kept 1 of 1 promise (1 on time).")

    def test_no_date_never_on_time_or_late(self):
        items = [P("a", "mine", "kept", closed="2026-12-30"), P("b", "mine", "open"),
                 P("c", "mine", "dropped", closed="2026-12-30")]
        m = stats.score(items, THU)["mine"]
        self.assertEqual((m["kept"], m["dropped"], m["open"], m["late"]), (1, 1, 1, 0))
        self.assertEqual((m["on_time"], m["kept_late"]), (0, 0))
        self.assertEqual(stats.score(items, THU)["line"], "You kept 1 of 2 promises, 1 not due yet.")

    def test_nothing_due_yet(self):
        line = stats.score([P("a", "mine", "open", due="2027-01-05")], THU)["line"]
        self.assertEqual(line, "1 promise made by you, none due yet.")


class Recap(unittest.TestCase):
    def setUp(self):
        ledger.HOME = tempfile.mkdtemp()
        gateway.SENT.clear()
        gateway.TABLES.clear()

    def test_recap_content(self):
        items = mixed() + [P("old", "mine", "kept", sent="2026-12-20", closed="2026-12-21", what="old thing")]
        text = stats.recap(items, THU)
        self.assertTrue(text.startswith("Your week, 2026-12-25 to 2026-12-31"))
        self.assertIn("Made: 8 (6 by you, 2 to you)", text)  # the 20 Dec one is outside the week
        self.assertIn("Kept: 4", text)
        self.assertIn("- You promised Ravi: thing 2 (kept 2026-12-30)", text)  # kept late, but no "was due" here
        self.assertNotIn("old thing", text)
        self.assertIn("Still late: 2", text)
        self.assertIn("You promised Ravi: review the PR (was due 2026-12-29)", text)
        self.assertIn("Landlord promised you: send the plumber (was due 2026-12-30)", text)
        self.assertIn("Coming up in the next 7 days: 1", text)
        self.assertIn("You promised Ravi: call mum (due 2027-01-03)", text)
        self.assertTrue(text.endswith("Score: " + stats.score(items, THU)["line"]))

    def test_recap_empty(self):
        text = stats.recap([], THU)
        self.assertIn("Made: 0", text)
        self.assertTrue(text.endswith("Score: No promises yet."))

    def test_morning_ends_with_score(self):
        ledger.save(mixed())
        text, _ = agent.morning(THU)
        self.assertTrue(text.endswith(stats.score(mixed(), THU)["line"]))

    def test_recap_send_has_its_own_github_guard(self):
        cfg = config.load()
        cfg["notify"] = ["github"]
        cfg["github_inbox_repo"] = REPO
        config.save(cfg)
        ledger.save(mixed())
        _, sent = agent.morning(THU)
        self.assertEqual(sent, ["github"])
        _, sent = agent.recap(THU, send=True)  # the morning list does not block the recap
        self.assertEqual(sent, ["github"])
        _, sent = agent.recap(THU, send=True)  # but the recap goes once a day
        self.assertEqual(sent, ["github (already sent today)"])
        _, sent = agent.morning(THU)
        self.assertEqual(sent, ["github (already sent today)"])
        saved = config.load()
        self.assertEqual((saved["github_inbox_last"], saved["github_recap_last"]), ("2026-12-31", "2026-12-31"))
        bodies = [s[3]["body"] for s in gateway.SENT if s[0] == "github" and s[1] == "POST" and "body" in s[3]
                  and s[2].endswith("/comments")]
        self.assertEqual(len(bodies), 2)
        self.assertIn("Your week", bodies[1])

    def test_cli_recap_prints_and_does_not_send(self):
        ledger.save(mixed())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["pk", "recap"])
        self.assertIn("Your week", out.getvalue())
        self.assertNotIn("sent to:", out.getvalue())
        self.assertEqual(gateway.SENT, [])

    def test_page_has_score_strip(self):
        ledger.save(mixed())
        self.assertIn("class='sub score'", web.page())


if __name__ == "__main__":
    unittest.main()
