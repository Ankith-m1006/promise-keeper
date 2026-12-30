import datetime as dt
import unittest

from pk.dates import parse_due
from pk.extract import find_promises

SUN = dt.date(2026, 12, 27)  # a Sunday


def msg(text, mine=True, date="2026-12-27"):
    return {"id": "m1", "source": "gmail", "from": "Ankith <a@x.com>", "to": "Ravi Kumar <ravi@x.com>",
            "date": date, "subject": "Deck", "text": text, "mine": mine, "link": "https://mail/1"}


class Dates(unittest.TestCase):
    def check(self, text, want):
        d, _ = parse_due(text, SUN)
        self.assertEqual(d, want, text)

    def test_words(self):
        self.check("by Friday", dt.date(2027, 1, 1))
        self.check("tomorrow", dt.date(2026, 12, 28))
        self.check("tonight", SUN)
        self.check("next week", dt.date(2026, 12, 28))
        self.check("end of the week", dt.date(2027, 1, 1))
        self.check("in 3 days", dt.date(2026, 12, 30))
        self.check("on 5 Jan", dt.date(2027, 1, 5))
        self.check("Jan 5th", dt.date(2027, 1, 5))
        self.check("by the 30th", dt.date(2026, 12, 30))
        self.check("on Sunday", dt.date(2027, 1, 3))
        self.check("next Sunday", dt.date(2027, 1, 3))
        self.check("nothing here", None)


class Extract(unittest.TestCase):
    def test_mine(self):
        p = find_promises(msg("Hi Ravi,\n\nThanks for the call. I'll send you the deck by Friday.\n\nBest,\nAnkith"))
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]["what"], "send you the deck by Friday")
        self.assertEqual(p[0]["due"], "2027-01-01")
        self.assertEqual(p[0]["person"], "Ravi Kumar")
        self.assertEqual(p[0]["direction"], "mine")

    def test_to_me(self):
        p = find_promises(msg("Sure, we will share the invoice tomorrow.", mine=False))
        self.assertEqual(p[0]["direction"], "to_me")
        self.assertEqual(p[0]["person"], "Ankith")
        self.assertEqual(p[0]["due"], "2026-12-28")

    def test_not_promises(self):
        for t in ["Let me know if that works.", "Talk to you soon.", "I won't be able to make it.",
                  "See you tomorrow!", "I'll never understand Excel.", "Would you send it?"]:
            self.assertEqual(find_promises(msg(t)), [], t)

    def test_quoted_reply_ignored(self):
        t = "Sounds good.\n\nOn Sat, Ravi wrote:\n> I'll pay the invoice on Monday."
        self.assertEqual(find_promises(msg(t)), [])

    def test_leave_it_with_me(self):
        p = find_promises(msg("The visa letter? Leave it with me, done by Tuesday."))
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]["due"], "2026-12-29")

    def test_let_me(self):
        p = find_promises(msg("Let me check with the landlord and get back to you in two days."))
        self.assertEqual(p[0]["due"], "2026-12-29")


if __name__ == "__main__":
    unittest.main()


class GroupAndVagueTest(unittest.TestCase):
    def test_soon_has_no_made_up_date(self):
        import datetime as dt
        from pk import dates
        d, words = dates.parse_due("We'll open bounties soon.", dt.date(2026, 12, 29))
        self.assertIsNone(d)
        self.assertEqual(words, "soon")

    def test_same_words_to_many_people_is_one_promise(self):
        from pk import ledger
        base = {"direction": "mine", "what": "open bounties soon", "quote": "We'll open bounties soon.", "status": "open"}
        new = [dict(base, id=f"x{i}", person=f"user{i}") for i in range(5)]
        items = []
        added = ledger.add(items, new)
        self.assertEqual(len(items), 1)
        self.assertEqual(len(added), 1)
        self.assertEqual(ledger.who(items[0]), "user0 and 4 others")
