"""Screen captures (ML Kit blocks on a 1080x2400 phone) and shared text -> messages -> promises."""
import re
import unittest

from pk import screen
from pk.extract import find_promises


def B(text, left, top, right, bottom):
    return {"text": text, "left": left, "top": top, "right": right, "bottom": bottom}


STATUS = [B("14:05", 40, 28, 140, 68), B("VoLTE", 760, 30, 860, 66), B("87%", 960, 28, 1040, 68)]
TIMESTAMP = re.compile(r"\b\d{1,2}[:.]\d{2}\b|✓|\bpm\b|\bam\b", re.I)


def capture(app, label, blocks, at="2026-12-31T14:05:00+05:30"):
    return {"app": app, "app_label": label, "width": 1080, "height": 2400, "captured_at": at,
            "blocks": STATUS + blocks}


def promises(msgs):
    out = []
    for m in msgs:
        out += find_promises(m)
    return out


class Base(unittest.TestCase):
    EXACT = ("Message", "Today", "Yesterday", "Reply", "Forward", "Sent", "Inbox")
    ANYWHERE = ("online", "last seen", "typing", "VoLTE", "87%", "encrypted", "tap here", "Type a message",
                "Write a message")

    def clean(self, msgs):
        for m in msgs:
            self.assertFalse(TIMESTAMP.search(m["text"]), m["text"])
            for c in self.EXACT:
                self.assertNotIn(c.lower(), [w.strip().lower() for w in m["text"].split("\n")], m["text"])
            for c in self.ANYWHERE:
                self.assertNotIn(c.lower(), m["text"].lower(), m["text"])
            self.assertEqual(len(m["id"]), 16)
            self.assertEqual(m["link"], "")
            for k in ("id", "source", "from", "to", "date", "subject", "text", "link", "mine", "app_label"):
                self.assertIn(k, m)


class WhatsAppChat(Base):
    def payload(self):
        return capture("com.whatsapp", "WhatsApp", [
            B("Ravi Kumar", 180, 120, 450, 170), B("online", 180, 176, 300, 210),
            B("Today", 480, 330, 600, 370),
            B("Messages and calls are end-to-end encrypted. No one outside of this chat,\n"
              "not even WhatsApp, can read or listen to them. Tap to learn more.", 90, 400, 990, 500),
            B("Hey, did you get a chance to look at the", 40, 600, 700, 645),
            B("numbers?", 40, 655, 220, 700), B("2:01 pm", 560, 705, 690, 740),
            B("Yes! I'll send the deck by Monday", 380, 800, 960, 845), B("2:03 pm ✓✓", 850, 850, 1040, 885),
            B("Sure, will pay you back on the 30th", 40, 950, 700, 995),
            B("for the tickets 2:04 pm", 40, 1005, 520, 1050),
            B("No rush", 760, 1100, 950, 1145), B("2:05 pm ✓✓", 960, 1110, 1060, 1145),
            B("Message", 130, 2250, 400, 2300),
        ])

    def test_who_said_what(self):
        msgs = screen.messages(self.payload())
        self.clean(msgs)
        got = [(m["from"], m["to"], m["mine"], m["text"]) for m in msgs]
        self.assertEqual(got, [
            ("Ravi Kumar", "me", False, "Hey, did you get a chance to look at the numbers?"),
            ("me", "Ravi Kumar", True, "Yes! I'll send the deck by Monday"),
            ("Ravi Kumar", "me", False, "Sure, will pay you back on the 30th for the tickets"),
            ("me", "Ravi Kumar", True, "No rush"),
        ])
        m = msgs[1]
        self.assertEqual((m["source"], m["date"], m["subject"], m["app_label"]),
                         ("screen", "2026-12-31", "WhatsApp · Ravi Kumar", "WhatsApp"))

    def test_ids_stable(self):
        a, b = screen.messages(self.payload()), screen.messages(self.payload())
        self.assertEqual([m["id"] for m in a], [m["id"] for m in b])
        self.assertEqual(len({m["id"] for m in a}), len(a))

    def test_promises_both_ways(self):
        ps = promises(screen.messages(self.payload()))
        by = {p["direction"]: p for p in ps}
        self.assertEqual(len(ps), 2)
        self.assertEqual(by["mine"]["person"], "Ravi Kumar")
        self.assertEqual(by["mine"]["what"], "send the deck by Monday")
        self.assertEqual((by["mine"]["due"], by["mine"]["due_words"]), ("2027-01-04", "monday"))
        self.assertEqual(by["to_me"]["person"], "Ravi Kumar")
        self.assertIn("pay you back on the 30th", by["to_me"]["what"])
        self.assertEqual((by["to_me"]["due"], by["to_me"]["due_words"]), ("2027-01-30", "on the 30th"))


class WhatsAppGroup(Base):
    def payload(self):
        return capture("com.whatsapp", "WhatsApp", [
            B("Goa Trip", 180, 120, 380, 170), B("Ravi, Priya, You", 180, 176, 480, 210),
            B("30 December 2026", 400, 330, 680, 370),
            B("~ Priya", 40, 400, 200, 440), B("+91 98765 43210", 230, 400, 520, 440),
            B("I'll book the cab for Saturday", 40, 452, 640, 497), B("9:10 pm", 560, 502, 690, 535),
            B("Ravi", 40, 600, 150, 640),
            B("Will share the hotel list tomorrow", 40, 652, 720, 697), B("9:12 pm", 590, 702, 720, 735),
            B("Also bringing the speaker", 40, 790, 560, 835), B("9:13 pm", 430, 840, 560, 873),
            B("I'll transfer my share tonight", 420, 950, 960, 995), B("9:15 pm ✓✓", 850, 1000, 1040, 1035),
            B("Type a message", 130, 1480, 450, 1530),
            B("Thanks", 80, 1590, 300, 1640), B("the", 470, 1590, 610, 1640), B("and", 780, 1590, 950, 1640),
            B("q w e r t y u i o p", 20, 1700, 1060, 1780), B("a s d f g h j k l", 60, 1830, 1020, 1910),
            B("z x c v b n m", 160, 1960, 920, 2040), B("?123", 30, 2090, 150, 2150),
            B("English", 400, 2090, 680, 2150),
        ])

    def test_senders(self):
        msgs = screen.messages(self.payload())
        self.clean(msgs)
        got = [(m["from"], m["to"], m["mine"], m["text"]) for m in msgs]
        self.assertEqual(got, [
            ("Priya", "me", False, "I'll book the cab for Saturday"),
            ("Ravi", "me", False, "Will share the hotel list tomorrow"),
            ("Ravi", "me", False, "Also bringing the speaker"),
            ("me", "Goa Trip", True, "I'll transfer my share tonight"),
        ])
        self.assertTrue(all(m["subject"] == "WhatsApp · Goa Trip" for m in msgs))
        joined = " ".join(m["text"] for m in msgs)
        for leak in ("Thanks", "English", "?123", "q w e", "98765", "December"):
            self.assertNotIn(leak, joined)

    def test_promises(self):
        ps = {p["quote"]: p for p in promises(screen.messages(self.payload()))}
        cab = ps["I'll book the cab for Saturday"]
        self.assertEqual((cab["direction"], cab["person"], cab["due_words"]), ("to_me", "Priya", "saturday"))
        hotel = ps["Will share the hotel list tomorrow"]
        self.assertEqual((hotel["direction"], hotel["person"], hotel["due"]), ("to_me", "Ravi", "2027-01-01"))
        mine = ps["I'll transfer my share tonight"]
        self.assertEqual((mine["direction"], mine["person"], mine["due"]), ("mine", "Goa Trip", "2026-12-31"))


class Telegram(Base):
    def payload(self):
        return capture("org.telegram.messenger", "Telegram", [
            B("Meera", 190, 115, 330, 165), B("last seen recently", 190, 172, 480, 208),
            B("December 30", 430, 330, 650, 370),
            B("Let me check the venue and get back to you", 40, 420, 760, 465),
            B("by Friday 10:40", 40, 475, 400, 520),
            B("I'll review your draft tonight 10:42 ✓✓", 300, 600, 1040, 645),
            B("Write a message...", 130, 2250, 500, 2300),
        ])

    def test_chat(self):
        msgs = screen.messages(self.payload())
        self.clean(msgs)
        self.assertEqual([(m["from"], m["to"], m["text"]) for m in msgs], [
            ("Meera", "me", "Let me check the venue and get back to you by Friday"),
            ("me", "Meera", "I'll review your draft tonight"),
        ])
        ps = {p["direction"]: p for p in promises(msgs)}
        self.assertEqual((ps["to_me"]["person"], ps["to_me"]["due_words"]), ("Meera", "friday"))
        self.assertEqual((ps["mine"]["person"], ps["mine"]["due_words"]), ("Meera", "tonight"))


class Gmail(Base):
    def test_email_from_someone(self):
        msgs = screen.messages(capture("com.google.android.gm", "Gmail", [
            B("Invoice #114 for December", 40, 330, 760, 400), B("Inbox", 790, 345, 900, 385),
            B("P", 50, 480, 110, 540),
            B("Priya Shah", 170, 470, 420, 515), B("2:10 pm", 450, 472, 560, 508),
            B("to me ▾", 170, 522, 330, 557),
            B("Hi Ankith,", 40, 650, 300, 695),
            B("Thanks for the quick turnaround. I'll pay invoice", 40, 760, 1000, 805),
            B("#114 by the 30th.", 40, 815, 400, 860),
            B("Best,\nPriya", 40, 940, 200, 1050),
            B("Reply", 60, 2200, 300, 2260), B("Forward", 600, 2200, 900, 2260),
        ], at="2026-12-20T10:00:00+05:30"))
        self.clean(msgs)
        self.assertEqual(len(msgs), 1)
        m = msgs[0]
        self.assertEqual((m["from"], m["to"], m["mine"], m["subject"], m["date"]),
                         ("Priya Shah", "me", False, "Invoice #114 for December", "2026-12-20"))
        self.assertIn("I'll pay invoice #114 by the 30th.", m["text"])
        self.assertTrue(m["text"].startswith("Hi Ankith,"))
        ps = promises(msgs)
        self.assertEqual(len(ps), 1)
        self.assertEqual((ps[0]["direction"], ps[0]["person"], ps[0]["due"], ps[0]["due_words"]),
                         ("to_me", "Priya Shah", "2026-12-30", "by the 30th"))

    def test_email_i_sent(self):
        msgs = screen.messages(capture("com.google.android.gm", "Gmail", [
            B("Deck for Monday", 40, 330, 520, 400), B("Sent", 560, 345, 660, 385),
            B("A", 50, 480, 110, 540), B("me", 170, 470, 230, 515), B("11:15 pm", 260, 472, 400, 508),
            B("to Ravi ▾", 170, 522, 360, 557),
            B("Hi Ravi,", 40, 650, 260, 695),
            B("Good chat today. I'll share the final deck by Friday.", 40, 760, 1040, 805),
            B("Reply", 60, 2200, 300, 2260),
        ], at="2026-12-31T23:30:00-08:00"))
        self.clean(msgs)
        self.assertEqual(len(msgs), 1)
        m = msgs[0]
        self.assertEqual((m["from"], m["to"], m["mine"], m["subject"], m["date"]),
                         ("me", "Ravi", True, "Deck for Monday", "2026-12-31"))
        ps = promises(msgs)
        self.assertEqual((ps[0]["direction"], ps[0]["person"], ps[0]["due"]), ("mine", "Ravi", "2027-01-01"))


class KeepNote(Base):
    def test_note(self):
        msgs = screen.messages(capture("com.google.android.keep", "Keep Notes", [
            B("New year list", 40, 250, 500, 320),
            B("Call mom on Sunday", 40, 400, 480, 445),
            B("I'll renew the car insurance by Jan 5", 40, 520, 820, 565),
            B("and send the papers to Dad", 40, 575, 620, 620),
            B("Buy milk", 40, 700, 240, 745),
            B("Edited 2:05 pm", 380, 2280, 700, 2320),
        ]))
        self.clean(msgs)
        self.assertEqual([m["text"] for m in msgs], ["New year list", "Call mom on Sunday",
                                                     "I'll renew the car insurance by Jan 5 and send the papers to Dad",
                                                     "Buy milk"])
        self.assertTrue(all(m["mine"] and m["from"] == "me" and m["to"] == "Keep Notes" for m in msgs))
        ps = promises(msgs)
        self.assertEqual(len(ps), 1)
        self.assertEqual((ps[0]["direction"], ps[0]["due"]), ("mine", "2027-01-05"))


class Shared(Base):
    def test_ios_export(self):
        msgs = screen.messages({"app": "com.whatsapp", "app_label": "WhatsApp", "me": "Ankith",
                                "shared_at": "2026-12-31T15:00:00+05:30", "text":
                                "[30/12/26, 2:05 pm] Ravi: I'll send it by Friday\n"
                                "[30/12/26, 2:06 pm] Ankith: Thanks! I'll pay the advance tomorrow\n"
                                "[30/12/26, 2:07 pm] Ravi: ‎image omitted"})
        self.clean(msgs)
        self.assertEqual([(m["from"], m["to"], m["mine"], m["date"], m["text"]) for m in msgs], [
            ("Ravi", "me", False, "2026-12-30", "I'll send it by Friday"),
            ("me", "Ravi", True, "2026-12-30", "Thanks! I'll pay the advance tomorrow"),
        ])
        self.assertEqual(msgs[0]["source"], "share")
        ps = {p["direction"]: p for p in promises(msgs)}
        self.assertEqual((ps["to_me"]["person"], ps["to_me"]["due"]), ("Ravi", "2027-01-01"))
        self.assertEqual((ps["mine"]["person"], ps["mine"]["due"]), ("Ravi", "2026-12-31"))

    def test_android_export(self):
        msgs = screen.messages({"app": "com.whatsapp", "app_label": "WhatsApp", "shared_at": "2026-12-31",
                                "text":
                                "29/12/2026, 14:05 - Messages and calls are end-to-end encrypted. No one outside "
                                "of this chat, not even WhatsApp, can read or listen to them.\n"
                                "29/12/2026, 14:05 - Ravi: I'll call the plumber tomorrow\nand fix the tap\n"
                                "29/12/2026, 14:06 - You: Will send the keys tonight\n"
                                "29/12/2026, 14:07 - Ravi: This message was deleted"})
        self.clean(msgs)
        self.assertEqual([(m["from"], m["to"], m["mine"], m["date"], m["text"]) for m in msgs], [
            ("Ravi", "me", False, "2026-12-29", "I'll call the plumber tomorrow\nand fix the tap"),
            ("me", "Ravi", True, "2026-12-29", "Will send the keys tonight"),
        ])
        ps = {p["direction"]: p for p in promises(msgs)}
        self.assertEqual((ps["to_me"]["due"], ps["to_me"]["due_words"]), ("2026-12-30", "tomorrow"))
        self.assertEqual((ps["mine"]["person"], ps["mine"]["due"]), ("Ravi", "2026-12-29"))

    def test_one_sentence(self):
        msgs = screen.messages({"app": "com.google.android.apps.docs", "app_label": "Docs",
                                "text": "I'll send Meera the photos this weekend.",
                                "shared_at": "2026-12-31T09:00:00+05:30"})
        self.assertEqual(len(msgs), 1)
        m = msgs[0]
        self.assertEqual((m["from"], m["to"], m["mine"], m["source"], m["date"]),
                         ("me", "Docs", True, "share", "2026-12-31"))
        ps = promises(msgs)
        self.assertEqual((ps[0]["direction"], ps[0]["due"], ps[0]["due_words"]),
                         ("mine", "2027-01-02", "this weekend"))

    def test_one_sentence_with_speaker(self):
        msgs = screen.messages({"app": "com.whatsapp", "app_label": "WhatsApp",
                                "text": "Ravi: I'll return the book on Monday", "shared_at": "2026-12-31"})
        self.assertEqual((msgs[0]["from"], msgs[0]["to"], msgs[0]["mine"]), ("Ravi", "me", False))
        self.assertEqual(promises(msgs)[0]["direction"], "to_me")

    def test_empty(self):
        self.assertEqual(screen.messages({}), [])
        self.assertEqual(screen.messages({"app": "com.whatsapp", "blocks": []}), [])


if __name__ == "__main__":
    unittest.main()
