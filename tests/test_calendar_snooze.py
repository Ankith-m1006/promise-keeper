import datetime as dt
import os
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

os.environ["PK_FAKE"] = "1"
from pk import ical, ledger, remind, web  # noqa: E402

STAMP = dt.datetime(2026, 12, 31, 10, 0, tzinfo=dt.timezone.utc)
THU = dt.date(2026, 12, 31)  # a Thursday
MON = dt.date(2026, 12, 28)


def promise(**kw):
    p = {"id": "abc123def456", "direction": "mine", "person": "Ravi Kumar", "what": "send you the pitch deck by Monday",
         "quote": "I'll send you the pitch deck by Monday, promise; ok?", "due": "2027-01-04", "due_words": "by monday",
         "source": "gmail", "subject": "Deck", "link": "https://mail.example/1", "sent": "2026-12-31", "status": "open"}
    p.update(kw)
    return p


def unfold(text):
    return text.replace("\r\n ", "")


class Calendar(unittest.TestCase):
    def test_escape(self):
        self.assertEqual(ical.escape("a, b; c\\d\ne"), "a\\, b\\; c\\\\d\\ne")
        self.assertEqual(ical.escape("x\r\ny"), "x\\ny")

    def test_fold_at_75_octets(self):
        line = "DESCRIPTION:" + "x" * 200
        folded = ical.fold(line)
        parts = folded.split("\r\n")
        self.assertTrue(all(len(x.encode()) <= 75 for x in parts))
        self.assertEqual(len(parts[0].encode()), 75)
        self.assertTrue(all(x.startswith(" ") for x in parts[1:]))
        self.assertEqual(unfold(folded), line)

    def test_fold_keeps_utf8_whole(self):
        line = "SUMMARY:" + "→ ಕನ್ನಡ " * 20
        parts = ical.fold(line).split("\r\n")
        for x in parts:
            self.assertLessEqual(len(x.encode("utf-8")), 75)
            x.encode("utf-8").decode("utf-8")  # no split characters
        self.assertEqual(unfold(ical.fold(line)), line)

    def test_all_day_event(self):
        text = ical.one(promise(), STAMP)
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"))
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
        self.assertNotIn("\n", text.replace("\r\n", ""))  # CRLF only
        flat = unfold(text)
        self.assertIn("DTSTART;VALUE=DATE:20270104\r\n", flat)
        self.assertIn("DTEND;VALUE=DATE:20270105\r\n", flat)
        self.assertIn("UID:promise-abc123def456@promise-keeper\r\n", flat)
        self.assertIn("DTSTAMP:20261231T100000Z\r\n", flat)
        self.assertIn("SUMMARY:Promise: send you the pitch deck by Monday (to Ravi Kumar)\r\n", flat)
        self.assertIn("DESCRIPTION:\"I'll send you the pitch deck by Monday\\, promise\\; ok?\"\\nSaid 2026-12-31.\\n"
                      "https://mail.example/1\r\n", flat)
        self.assertIn("BEGIN:VALARM\r\nACTION:DISPLAY\r\n", flat)
        self.assertIn("TRIGGER;RELATED=START:PT9H\r\n", flat)
        self.assertEqual(flat.count("BEGIN:VEVENT"), 1)

    def test_summary_both_ways(self):
        self.assertEqual(ical.summary(promise(also=["Asha", "Ben"])),
                         "Promise: send you the pitch deck by Monday (to Ravi Kumar and 2 others)")
        self.assertEqual(ical.summary(promise(direction="to_me", person="Priya Shah", what="pay invoice #114")),
                         "Priya Shah promised: pay invoice #114")

    def test_feed_is_open_with_dates_only(self):
        items = [promise(id="a1"), promise(id="a2", due=None), promise(id="a3", status="kept"), promise(id="a4")]
        flat = unfold(ical.feed(items, STAMP))
        self.assertEqual(flat.count("BEGIN:VEVENT"), 2)
        self.assertIn("UID:promise-a1@", flat)
        self.assertIn("UID:promise-a4@", flat)
        self.assertEqual(ical.one(promise(due=None)).count("VEVENT"), 0)


class Snooze(unittest.TestCase):
    def test_tomorrow(self):
        items = [promise()]
        p = ledger.snooze(items, "abc123def456", "tomorrow", today=THU)
        self.assertEqual(p["due"], "2027-01-01")
        self.assertEqual(p["snoozed_from"], "2027-01-04")
        self.assertEqual(p["due_words"], "snoozed to Fri 1 Jan")

    def test_monday(self):
        items = [promise()]
        p = ledger.snooze(items, "abc123def456", "monday", today=THU)
        self.assertEqual(p["due"], "2027-01-04")
        self.assertEqual(p["due_words"], "snoozed to Mon 4 Jan")
        # on a Monday, "monday" means next week's
        p = ledger.snooze(items, "abc123def456", "monday", today=MON)
        self.assertEqual(p["due"], "2027-01-04")
        # a Sunday snoozes to the very next day
        self.assertEqual(ledger.snooze_date("monday", dt.date(2027, 1, 3)), dt.date(2027, 1, 4))

    def test_days_and_bad_input(self):
        self.assertEqual(ledger.snooze_date(3, THU), dt.date(2027, 1, 3))
        with self.assertRaises(ValueError):
            ledger.snooze_date("someday", THU)
        self.assertIsNone(ledger.snooze([promise()], "nope", "tomorrow", today=THU))

    def test_draft_keeps_the_words_that_were_said(self):
        p = promise(direction="to_me", person="Priya Shah", what="pay invoice #114 by the 30th",
                    due="2026-12-30", due_words="by the 30th")
        ledger.snooze([p], p["id"], "monday", today=THU)
        ledger.snooze([p], p["id"], "tomorrow", today=THU)
        self.assertEqual(p["first_due_words"], "by the 30th")
        self.assertEqual(p["snoozed_from"], "2027-01-04")
        d = remind.draft(p, THU)
        self.assertIn("you would pay invoice #114 by the 30th. Any update?", d)
        self.assertNotIn("snoozed", d)


class Routes(unittest.TestCase):
    def setUp(self):
        ledger.HOME = tempfile.mkdtemp()
        ledger.save([promise(id="a1"), promise(id="b2", due=None)])
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), web.H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_ics_one(self):
        with urllib.request.urlopen(self.base + "/ics?id=a1") as r:
            self.assertEqual(r.headers["Content-Type"], "text/calendar; charset=utf-8")
            self.assertEqual(r.headers["Content-Disposition"], 'attachment; filename="promise-a1.ics"')
            body = r.read().decode()
        self.assertIn("UID:promise-a1@promise-keeper", body)

    def test_ics_all_and_missing(self):
        with urllib.request.urlopen(self.base + "/ics") as r:
            self.assertEqual(unfold(r.read().decode()).count("BEGIN:VEVENT"), 1)
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(self.base + "/ics?id=b2")
        self.assertEqual(e.exception.code, 404)

    def test_snooze_post_and_card_buttons(self):
        page = web.page()
        self.assertIn("href='/ics?id=a1'", page)
        self.assertNotIn("href='/ics?id=b2'", page)
        self.assertIn("action='/snooze'", page)
        req = urllib.request.Request(self.base + "/snooze", data=b"id=a1&to=tomorrow", method="POST")
        with urllib.request.urlopen(req) as r:  # follows the 303 back to the page
            self.assertEqual(r.status, 200)
        p = next(x for x in ledger.load() if x["id"] == "a1")
        self.assertEqual(p["due"], (dt.date.today() + dt.timedelta(days=1)).isoformat())
        self.assertEqual(p["snoozed_from"], "2027-01-04")


if __name__ == "__main__":
    unittest.main()
