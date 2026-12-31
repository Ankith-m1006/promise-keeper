"""Saying yes to a question or a plan is a promise."""
import datetime as dt
import unittest
from unittest import mock

from pk import agree, ledger
from pk.dates import parse_due, parse_time
from pk.screen import messages

W, H = 1080, 2400


def chat(rows, app="com.whatsapp", at="2026-12-31T15:40:00+05:30", name="Rahul"):
    """rows: ("them"|"me"|"day", text). Boxes like a real WhatsApp screen, each message with its own time."""
    blocks = [{"text": "15:40", "left": 40, "top": 20, "right": 140, "bottom": 60},
              {"text": name, "left": 180, "top": 130, "right": 420, "bottom": 185},
              {"text": "online", "left": 180, "top": 190, "right": 300, "bottom": 222}]
    y = 420
    for who, text in rows:
        wide = min(700, 40 + 22 * len(text))
        if who == "day":
            blocks.append({"text": text, "left": 540 - wide // 2, "top": y, "right": 540 + wide // 2, "bottom": y + 40})
            y += 90
            continue
        l, r = (60, 60 + wide) if who == "them" else (1030 - wide, 1030)
        blocks.append({"text": text, "left": l, "top": y, "right": r, "bottom": y + 56})
        tl, tr = (l + 10, l + 130) if who == "them" else (900, 1020)
        blocks.append({"text": "3:21 pm", "left": tl, "top": y + 60, "right": tr, "bottom": y + 88})
        y += 150
    blocks.append({"text": "Message", "left": 120, "top": 2250, "right": 400, "bottom": 2300})
    return {"app": app, "app_label": "WhatsApp", "width": W, "height": H, "captured_at": at, "blocks": blocks}


def found(rows, **kw):
    p = chat(rows, **kw)
    return [x for _, x in agree.find(messages(p), dt.date.fromisoformat(p["captured_at"][:10]))]


class SaidYes(unittest.TestCase):
    def one(self, rows, **want):
        got = found(rows)
        self.assertEqual(len(got), 1, got)
        for k, v in want.items():
            self.assertEqual(got[0][k], v, (k, got[0]))
        return got[0]

    def test_the_chat_that_was_missed(self):
        for rows in (
            [("them", "Tomorrow 2 p.m. we have a meeting. Do you join?"), ("me", "Yes")],
            [("them", "tomorrow 2 pm we have a meeting"), ("them", "do you join?"), ("me", "yes")],
            [("them", "Hi"), ("me", "hey"), ("them", "Tmrw 2pm meeting, will u join"), ("me", "Yeah sure")],
        ):
            self.one(rows, direction="mine", person="Rahul", what="join the meeting", due="2027-01-01", due_time="14:00")

    def test_plans_and_requests(self):
        self.one([("them", "Let's meet on Saturday at 5"), ("me", "Ok")], direction="mine", due="2027-01-02", due_time="17:00")
        self.one([("them", "Can you send me your notes tonight?"), ("me", "sure")],
                 direction="mine", what="send them my notes tonight", due="2026-12-31", due_time=None)
        self.one([("me", "Can you send me the photos tomorrow?"), ("them", "Yes")],
                 direction="to_me", person="Rahul", what="send me the photos tomorrow", due="2027-01-01")
        self.one([("them", "Please book the tickets"), ("me", "Done \U0001F44D")], direction="mine", what="book the tickets", due=None)
        self.one([("them", "Will you come to dinner day after tomorrow?"), ("me", "haan pakka")], due="2027-01-02")

    def test_not_promises(self):
        for rows in (
            [("them", "Can you hear me?"), ("me", "Yes")],
            [("them", "Do you like it?"), ("me", "Yes")],
            [("them", "Did you go to the meeting yesterday?"), ("me", "Yes")],
            [("them", "Meeting tomorrow 2pm, will you join?"), ("me", "No, I'm busy")],
            [("them", "Meeting tomorrow 2pm, will you join?"), ("me", "Yes but not sure")],
            [("them", "Meeting tomorrow 2pm, will you join?"), ("me", "ok let me check")],
            [("them", "Meeting tomorrow 2pm, will you join?")],
            [("them", "I want to sleep"), ("me", "ok")],
            [("them", "Good morning"), ("me", "Yes")],
            [("them", "Please don't worry"), ("me", "ok")],
        ):
            self.assertEqual(found(rows), [], rows)

    def test_tomorrow_is_counted_from_the_day_it_was_said(self):
        rows = [("day", "Yesterday"), ("them", "Meeting tomorrow 2pm, will you join?"), ("me", "Yes")]
        self.assertEqual(found(rows)[0]["due"], "2026-12-31")
        old = [("day", "20 December 2026"), ("them", "Meeting tomorrow 2pm, will you join?"), ("me", "Yes")]
        self.assertEqual(found(old), [], "that meeting is long gone")


class SharedScreenshot(unittest.TestCase):
    ROWS = [("them", "Tomorrow 2 p.m. we have a meeting. Do you join?"), ("me", "Yes")]

    def got(self, **extra):
        p = dict(chat(self.ROWS, app="screenshot"), app_label="Screenshot", **extra)
        return [x for _, x in agree.find(messages(p), dt.date(2026, 12, 31))]

    def test_bubbles_without_an_app_name(self):
        self.assertEqual([(x["direction"], x["person"], x["due_time"]) for x in self.got(looks_like_chat=True)],
                         [("mine", "Rahul", "14:00")])
        for extra in ({}, {"looks_like_chat": False}, {"looks_like_chat": "yes"}):
            self.assertEqual(self.got(**extra), [], "a page that is not a chat stays a page")

    def test_a_named_app_is_never_overruled(self):
        p = dict(chat(self.ROWS, app="com.google.android.keep"), looks_like_chat=True)
        self.assertEqual(agree.find(messages(p), dt.date(2026, 12, 31)), [])


class Pipeline(unittest.TestCase):
    def run_it(self, store, rows, **kw):
        from pk import api
        return api.run(chat(rows, **kw), store)

    def test_end_to_end_and_no_duplicates(self):
        class Store:
            owner = False
            items = []

            def load(self):
                return self.items

            def save(self, items):
                self.items = items
        st = Store()
        rows = [("them", "Tomorrow 2 p.m. we have a meeting. Do you join?"), ("me", "Yes")]
        r = self.run_it(st, rows)
        self.assertEqual((r["new"], r["found"][0]["due_time"]), (1, "14:00"))
        self.assertEqual(self.run_it(st, rows)["new"], 0)
        rows2 = [("them", "Tomorrow 2 p.m. we have a meeting. Will you join?"), ("me", "Yes, I'll join")]
        st2 = type("S", (Store,), {"items": []})()
        r = self.run_it(st2, rows2)
        self.assertEqual([(p["what"], p["due"], p["due_time"]) for p in r["found"]], [("join the meeting", "2027-01-01", "14:00")])
        st.items[0]["status"] = "done"
        self.assertEqual(self.run_it(st, rows)["new"], 0, "the same meeting is not added again after it is done")
        self.assertEqual(self.run_it(st, rows, at="2027-01-07T15:40:00+05:30")["new"], 1, "next week's meeting is new")


class Times(unittest.TestCase):
    def test_parse_time(self):
        for t, want in {"2 p.m.": "14:00", "2pm": "14:00", "2:30 PM": "14:30", "12 am": "00:00", "12pm": "12:00", "at 14:05": "14:05",
                        "at 5": "17:00", "at 10": "10:00", "by 5 jan": None, "at 5 days": None, "invoice 114": None,
                        "version 2.30": None, "by the 5th": None}.items():
            self.assertEqual(parse_time(t), want, t)

    def test_day_after_tomorrow(self):
        self.assertEqual(parse_due("day after tomorrow", dt.date(2026, 12, 31))[0], dt.date(2027, 1, 2))
        self.assertEqual(parse_due("tmrw", dt.date(2026, 12, 31))[0], dt.date(2027, 1, 1))


if __name__ == "__main__":
    unittest.main()
