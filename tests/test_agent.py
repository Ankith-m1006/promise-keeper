import datetime as dt
import os
import tempfile
import unittest

os.environ["PK_FAKE"] = "1"
from pk import agent, box, config, gateway, ledger, web  # noqa: E402

MON = dt.date(2026, 12, 28)


class Agent(unittest.TestCase):
    def setUp(self):
        ledger.HOME = tempfile.mkdtemp()
        gateway.SENT.clear()
        box._folder_id = None
        cfg = config.load()
        cfg["sources"]["sample"] = True
        cfg["box"] = True
        cfg["lookback_days"] = 7
        config.save(cfg)

    def test_scan_and_morning(self):
        new, errors = agent.scan(MON)
        self.assertEqual(errors, {})
        items = ledger.load()
        what = {p["what"]: p for p in items}
        self.assertIn("send you the pitch deck by Monday", what)
        self.assertEqual(what["send you the pitch deck by Monday"]["status"], "kept")  # s4 delivered it
        self.assertEqual(what["pay invoice #114 by the 30th"]["direction"], "to_me")
        self.assertEqual(what["pay invoice #114 by the 30th"]["due"], "2026-12-30")
        self.assertEqual(what["call you on Sunday evening"]["due"], "2027-01-03")
        self.assertEqual(what["send the plumber tomorrow morning"]["due"], "2026-12-28")
        self.assertEqual(what["review the PR tonight"]["due"], "2026-12-27")
        self.assertEqual(len(items), 5)
        # Box got the folder, the ledger and one note per promise
        posts = [s for s in gateway.SENT if s[0] == "box" and s[1] == "POST"]
        self.assertEqual(posts[0][2], "/2.0/folders")
        self.assertEqual(len(posts), 1 + 1 + 5)
        # morning: plumber due today (to me), PR review late (mine)
        text, sent = agent.morning(MON)
        self.assertIn("Landlord promised you: send the plumber tomorrow morning", text)
        self.assertIn("You promised Team: review the PR tonight (was due 2026-12-27)", text)
        self.assertNotIn("pitch deck", text)

    def test_switched_off_app_is_never_read(self):
        cfg = config.load()
        cfg["sources"]["sample"] = False
        config.save(cfg)
        new, _ = agent.scan(MON)
        self.assertEqual(new, [])

    def test_ask(self):
        agent.scan(MON)
        items = ledger.load()
        self.assertEqual(ledger.ask(items, "What did I promise Ravi?")[0]["what"], "send you the pitch deck by Monday")
        self.assertEqual(ledger.ask(items, "What does Priya owe me?")[0]["person"], "Priya Shah")

    def test_page_renders(self):
        agent.scan(MON)
        html = web.page("what did I promise mum")
        self.assertIn("call you on Sunday evening", html)
        self.assertIn("Draft a polite follow-up", html)

    def test_page_lists_everyone_a_grouped_promise_went_to(self):
        base = {"direction": "mine", "what": "open bounties soon", "quote": "We'll open bounties soon.",
                "status": "open", "source": "github", "sent": "2026-12-28", "link": ""}
        items = []
        ledger.add(items, [dict(base, id=f"x{i}", person=f"user{i}") for i in range(4)])
        ledger.save(items)
        html = web.page()
        self.assertIn("<details class=people>", html)
        self.assertIn("and 3 others", html)
        for i in range(4):
            self.assertIn(f"<li>user{i}</li>", html)

    def test_gmail_is_not_a_switch(self):
        html = web.page()
        self.assertNotIn("name=gmail", html)
        self.assertIn("Not available<br>on this Sprite", html)


if __name__ == "__main__":
    unittest.main()


class Drafts(unittest.TestCase):
    def test_drafts(self):
        from pk import remind
        base = {"direction": "mine", "person": "Ravi Kumar", "due": "2026-12-28", "due_words": "by monday"}
        d = remind.draft(dict(base, what="send you the pitch deck by Monday"), MON)
        self.assertIn("here is the pitch deck (attached)", d)
        d = remind.draft(dict(base, what="review the PR tonight", due_words="tonight"), MON)
        self.assertIn("I said I would review the PR, and it's done", d)
        d = remind.draft(dict(base, direction="to_me", person="Priya Shah", what="pay invoice #114 by the 30th",
                              due="2026-12-30", due_words="by the 30th"), MON)
        self.assertIn("Hi Priya", d)
        self.assertIn("you would pay invoice #114 by the 30th", d)
