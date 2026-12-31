"""The connector tools against a fake gateway. Replies are copied in shape from each provider's own docs.
Nothing here talks to a live service, so passing means "matches the docs", not "tested live"."""
import base64
import datetime as dt
import json
import os
import pkgutil
import re
import stat
import tempfile
import unittest
import urllib.error
from unittest import mock

os.environ["PK_FAKE"] = "1"
import pk.tools as tools  # noqa: E402
from pk import config, gateway, ledger  # noqa: E402

PAGE = "b55c9c91-384d-452b-81db-d1ef79372b75"
LINKED = "https://www.notion.so/b55c9c91384d452b81dbd1ef79372b75"
MINE = {"agentmail", "composio", "slack", "slack_bot", "notion", "calendly", "tavily", "exa", "linkup", "firecrawl", "linear", "asana",
        "discord", "pushover", "resend", "postmark", "nightmail", "tomorrow_io", "deepgram", "airtable", "gitlab", "pinecone"}
CFG = {"composio_gmail_account": "ca_mail1", "composio_calendar_account": "ca_cal1", "pushover_user": "u" * 30,
       "discord_channel": "319674150115610528", "resend_from": "Ankith <me@example.com>", "postmark_from": "me@example.com",
       "nightmail_from": "me@example.com", "asana_workspace": "12345"}
NV = {"Notion-Version": "2026-03-11"}


class Base(unittest.TestCase):
    def setUp(self):
        self.tables, self.cfg, self.calls, self.real = {}, dict(CFG), [], gateway.request
        for p in (mock.patch.object(gateway, "FAKE", True), mock.patch.object(gateway, "TABLES", self.tables),
                  mock.patch.object(gateway, "SENT", []), mock.patch.object(config, "load", lambda: self.cfg),
                  mock.patch.object(gateway, "request", self.request)):
            p.start()
            self.addCleanup(p.stop)
        self.tools = tools.load_all()

    def request(self, provider, method, path, body=None, headers=None, raw=False, query=None):
        self.calls.append({"headers": headers, "query": query or {}, "raw": raw})
        return self.real(provider, method, path, body, headers=headers, raw=raw, query=query)

    def run_tool(self, name, /, **args):
        return self.tools[name].run(args)

    def preview(self, name, /, **args):
        t = self.tools[name]
        return t.preview(t.check(args))

    def refused(self, name, words="", /, **args):
        """The tool says no by itself: nothing is sent."""
        with self.assertRaises(ValueError) as e:
            self.run_tool(name, **args)
        self.assertEqual(gateway.SENT, [], name)
        self.assertIn(words, str(e.exception))


class Everything(Base):
    def test_every_module_loads_with_unique_names_and_previews(self):
        names = [m.name for m in pkgutil.iter_modules(tools.__path__)]
        self.assertLessEqual(MINE, set(names))
        mine = [t for t in self.tools.values() if t.provider in MINE]
        self.assertEqual({t.provider for t in mine}, MINE)
        self.assertEqual(len({t.name for t in mine}), 52)
        for t in mine:
            self.assertEqual(t.kind == "write", callable(t.preview), t.name)
            self.assertLessEqual(t.optional, set(t.params), t.name)
            self.assertTrue(t.about.endswith(".") and "\n" not in t.about and all(t.params.values()), t.name)

    def test_a_missing_argument_is_refused_by_every_tool(self):
        for t in self.tools.values():
            if t.provider in MINE and set(t.params) - t.optional:
                with self.assertRaisesRegex(ValueError, "missing"):
                    t.run({})
        self.assertEqual(gateway.SENT, [])

    def test_a_preview_shows_all_the_text_and_never_fails(self):
        long = "start " + "x" * 9000 + " end"
        for t in self.tools.values():
            if t.provider in MINE and t.kind == "write":
                args = {k: long if k in ("text", "fields", "about") else "bad\r\nBcc: spy@example.com" for k in t.params}
                p = t.preview(args)
                self.assertNotIn("\nBcc:", p, t.name)
                for k in ("text", "about", "fields"):
                    if k in args:
                        self.assertIn(long, p, t.name)

    def test_limits(self):
        self.tables["agentmail"] = {"GET /v0/inboxes": {"inboxes": [{"inbox_id": f"i{i}"} for i in range(80)]}}
        for limit, sent in (("", 10), ("3", 3), ("9999", 50), ("0", 1)):
            self.assertEqual(len(self.run_tool("agentmail_inboxes", limit=limit)), sent)
            self.assertEqual(self.calls[-1]["query"]["limit"], sent)
        self.assertEqual(len(self.run_tool("agentmail_inboxes")), 10)
        with self.assertRaisesRegex(ValueError, "limit"):
            self.run_tool("agentmail_inboxes", limit="all")


class Errors(Base):
    def broken(self, error):
        return mock.patch.object(gateway, "request", mock.Mock(side_effect=error))

    def test_an_error_reply_is_short_and_has_no_credentials(self):
        reply = b'{"type":"error","message":"API key is invalid","authorization":"Bearer re_secret123456789"}'
        with self.broken(RuntimeError(f"resend POST /emails: 401 {reply!r}")):
            with self.assertRaises(RuntimeError) as e:
                self.run_tool("resend_send", to="a@example.com", subject="Hi", text="Hello")
        self.assertEqual(str(e.exception), "resend: it refused the key (401): API key is invalid")
        with self.broken(RuntimeError("exa POST /search: 500 b'token=abcdef123456 <html>'")):
            with self.assertRaises(RuntimeError) as e:
                self.run_tool("exa_search", query="x")
        self.assertEqual(str(e.exception), "exa: it had a problem, try later (500)")
        with self.broken(RuntimeError("""exa POST /search: 400 b'{"error":"bad header Authorization: abcdef123456"}'""")):
            with self.assertRaises(RuntimeError) as e:
                self.run_tool("exa_search", query="x")
        self.assertNotIn("abcdef", str(e.exception))

    def test_no_answer_to_a_write_warns_that_it_may_have_gone_through(self):
        with self.broken(urllib.error.URLError("timed out")):
            with self.assertRaisesRegex(RuntimeError, "may have gone through"):
                self.run_tool("slack_post", channel="C012AB3CD", text="hi")
            with self.assertRaisesRegex(RuntimeError, "^agentmail: no answer$"):
                self.run_tool("agentmail_inboxes")

    def test_not_connected_is_left_as_it_is(self):
        with self.broken(gateway.NotConnected("slack: no connected connector")), self.assertRaises(gateway.NotConnected):
            self.run_tool("slack_find", name="x")

    def test_errors_that_come_with_a_200(self):
        ran = "/api/v3.1/tools/execute/GMAIL_SEND_EMAIL"
        self.tables.update({
            "slack": {"POST /api/chat.postMessage": {"ok": False, "error": "not_in_channel"}},
            "composio": {"POST " + ran: {"data": {}, "error": "Invalid To header", "successful": False}},
            "linear": {"POST /graphql": {"errors": [{"message": "Entity not found: Issue"}], "data": None}},
            "postmark": {"POST /email": {"ErrorCode": 406, "Message": "You tried to send to a recipient that has been marked as inactive."}},
            "pushover": {"POST /1/messages.json": {"user": "invalid", "errors": ["user identifier is invalid"], "status": 0}},
            "firecrawl": {"POST /v2/scrape": {"success": False, "error": "This website is not supported"}}})
        mail = {"to": "a@example.com", "subject": "Hi", "text": "Hello"}
        for name, args, says in (("slack_post", {"channel": "C012AB3CD", "text": "x"}, "invite it"), ("gmail_send", mail, "Invalid To header"),
                                 ("linear_comment", {"issue": "ENG-1", "text": "x"}, "Entity not found"), ("postmark_send", mail, "inactive"),
                                 ("pushover_notify", {"text": "x"}, "user identifier is invalid"),
                                 ("firecrawl_read", {"url": "https://example.com"}, "not supported")):
            with self.assertRaisesRegex(RuntimeError, says):
                self.run_tool(name, **args)


class Refused(Base):
    def test_no_header_injection_in_email(self):
        good = {"to": "a@example.com", "subject": "Hi", "text": "Hello"}
        extra = {"agentmail_send": {"inbox": "me@agentmail.to"}, "gmail_send": {}, "resend_send": {}, "postmark_send": {}, "nightmail_send": {}}
        for name, more in extra.items():
            for field in ("to", "cc", "subject"):
                for nl in ("\n", "\r\n", "\r", "\u2028", "\0"):
                    self.refused(name, "one line", **dict(good, **more, **{field: f"a@example.com{nl}Bcc: spy@example.com"}))
            for to in ("nobody", "a@example.com b@example.com", "A <a@example.com>", " , ", "a@example.com?bcc=b@example.com,x"):
                self.refused(name, "to", **dict(good, **more, to=to))
        for frm in ("me@example.com\nBcc: spy@example.com", "x@example.com, y@example.com", "Me <me@example.com> <b@example.com>"):
            self.refused("resend_send", "", sender=frm, **good)
        self.refused("calendar_create", "one line", title="x\ny", start="2027-01-05T10:00", end="2027-01-05T11:00")
        self.refused("agentmail_reply", "one line", inbox="i", message="m", to="a@example.com\nBcc: b@example.com", text="x")
        self.refused("gmail_reply", "one line", thread="169eefc8138e68ca", to="a@example.com\nBcc: b@example.com", text="x")

    def test_no_path_traversal_in_ids(self):
        ids = {"agentmail_search": [{"inbox": None}], "agentmail_read_message": [{"inbox": None, "message": "m"}, {"inbox": "i", "message": None}],
               "agentmail_read_thread": [{"inbox": "i", "thread": None}], "agentmail_reply": [{"inbox": "i", "message": None, "to": "a@b.co", "text": "x"}],
               "agentmail_send": [{"inbox": None, "to": "a@b.co", "subject": "s", "text": "x"}],
               "gmail_read": [{"message": None}], "gmail_reply": [{"thread": None, "to": "a@b.co", "text": "x"}],
               "slack_read": [{"channel": None}], "slack_post": [{"channel": None, "text": "x"}], "slack_bot_post": [{"channel": None, "text": "x"}],
               "notion_read": [{"page": None}], "notion_append": [{"page": None, "text": "x"}],
               "notion_create_page": [{"parent": None, "title": "t", "text": "x"}],
               "calendly_invitees": [{"meeting": None}], "calendly_link": [{"event_type": None}],
               "linear_comment": [{"issue": None, "text": "x"}], "asana_comment": [{"task": None, "text": "x"}],
               "asana_create": [{"name": "n", "project": None}], "discord_post": [{"channel": None, "text": "x"}],
               "airtable_tables": [{"base": None}], "airtable_find": [{"base": None, "table": "tblAAAAAAAA"}, {"base": "appAAAAAAAA", "table": None}],
               "airtable_add": [{"base": "appAAAAAAAA", "table": None, "fields": '{"a":1}'}],
               "gitlab_issue": [{"project": None, "issue": "1"}, {"project": "g/p", "issue": None}],
               "gitlab_comment": [{"project": None, "issue": "1", "text": "x"}]}
        for name, cases in ids.items():
            for case in cases:
                for bad in ("../../admin", "x/../y", "..", "a/b/..", "a?b=c#d/", "a b/..", "g/../p"):
                    self.refused(name, "", **{k: bad if v is None else v for k, v in case.items()})
        for key, tool, args in (("pinecone_index", "pinecone_recall", {"query": "x"}), ("asana_workspace", "asana_find", {"query": "x"})):
            self.cfg[key] = "../secrets"
            self.refused(tool, key, **args)

    def test_other_values_that_must_not_pass(self):
        for url in ("file:///etc/passwd", "http://localhost/", "https://u:p@example.com/", "https://example.com/\nx", "ftp://example.com"):
            self.refused("firecrawl_read", "url", url=url)
            self.refused("deepgram_transcribe", "url", url=url)
        self.refused("gitlab_comment", "command", project="g/p", issue="1", text="Done, thanks\n/close")
        self.refused("discord_post", "2,000", text="x" * 2001)
        self.refused("pushover_notify", "1,024", text="x" * 1025)
        self.refused("deepgram_speak", "2,000", text="x" * 2001)
        self.refused("notion_append", "100 lines", page=PAGE, text="\n".join("x" * 101))
        self.refused("airtable_add", "JSON object", base="appAAAAAAAA", table="tblAAAAAAAA", fields="[1]")
        self.refused("airtable_find", "go together", base="appAAAAAAAA", table="tblAAAAAAAA", field="Name")
        self.refused("airtable_find", "field", base="appAAAAAAAA", table="tblAAAAAAAA", field="Name} & {x", text="a")
        self.refused("calendar_create", "after start", title="t", start="2027-01-05T10:00", end="2027-01-05T09:00")
        self.refused("calendar_create", "need a time", title="t", start="2027-01-05", end="2027-01-06")
        self.refused("weather_forecast", "date", place="Bengaluru", day="tomorrow")
        self.cfg.clear()
        for name, args, says in (("gmail_search", {"query": "x"}, "composio_gmail_account"), ("pushover_notify", {"text": "x"}, "pushover_user"),
                                 ("discord_post", {"text": "x"}, "discord_channel"),
                                 ("resend_send", {"to": "a@b.co", "subject": "s", "text": "x"}, "resend_from")):
            self.refused(name, says, **args)


class Writes(Base):
    """Every write tool: the exact method, path and body, what the owner sees first, and what comes back."""

    def writes(self, name, args, method, path, body, reply, result, shows=(), headers=None):
        t = self.tools[name]
        del gateway.SENT[:], self.calls[:]
        self.tables.setdefault(t.provider, {})[f"{method} {path}"] = reply
        seen = self.preview(name, **args)
        self.assertEqual(gateway.SENT, [], "a preview must not call anything")
        for s in shows:
            self.assertIn(s, seen)
        self.assertEqual(self.run_tool(name, **args), result)
        sent = [(m, p, b, c) for (_, m, p, b), c in zip(gateway.SENT, self.calls) if m != "GET"][-1]
        self.assertEqual(sent[:3], (method, path, body))
        if headers:
            self.assertEqual(sent[3]["headers"], headers)
        return sent[3]

    def test_agentmail(self):
        ids = {"message_id": "<abc123@agentmail.to>", "thread_id": "thr_1"}
        out = {"sent": True, "id": "<abc123@agentmail.to>", "thread": "thr_1"}
        self.writes("agentmail_send", {"inbox": "me@agentmail.to", "to": "ravi@example.com, mira@example.com", "cc": "boss@example.com",
                                       "subject": "The deck", "text": "Here it is.\nAnkith"},
                    "POST", "/v0/inboxes/me%40agentmail.to/messages/send",
                    {"to": ["ravi@example.com", "mira@example.com"], "cc": ["boss@example.com"], "subject": "The deck", "text": "Here it is.\nAnkith"},
                    ids, out, ["From: me@agentmail.to", "To: ravi@example.com, mira@example.com", "Cc: boss@example.com", "Subject: The deck",
                               "Here it is.\nAnkith"])
        self.writes("agentmail_reply", {"inbox": "me@agentmail.to", "message": "<q1@mail.example.com>", "to": "ravi@example.com", "text": "Sent."},
                    "POST", "/v0/inboxes/me%40agentmail.to/messages/%3Cq1%40mail.example.com%3E/reply", {"to": ["ravi@example.com"], "text": "Sent."},
                    ids, out, ["To: ravi@example.com", "Reply to message", "Sent."])

    def composio(self, name, args, slug, account, arguments, data, result, shows):
        self.writes(name, args, "POST", f"/api/v3.1/tools/execute/{slug}", {"connected_account_id": account, "arguments": arguments, "version": "latest"},
                    {"data": data, "error": None, "successful": True, "log_id": "log_1"}, result, shows)

    def test_composio(self):
        sent = {"id": "19b11732c1b578fd", "threadId": "169eefc8138e68ca", "labelIds": ["SENT"]}
        out = {"sent": True, "id": "19b11732c1b578fd", "thread": "169eefc8138e68ca"}
        self.composio("gmail_send", {"to": "a@example.com, b@example.com", "cc": "c@example.com", "subject": "Hi", "text": "Hello"},
                      "GMAIL_SEND_EMAIL", "ca_mail1",
                      {"recipient_email": "a@example.com", "extra_recipients": ["b@example.com"], "cc": ["c@example.com"], "subject": "Hi",
                       "body": "Hello", "is_html": False, "include_signature": False, "user_id": "me"}, sent, out,
                      ["To: a@example.com, b@example.com", "Cc: c@example.com", "Subject: Hi", "Hello"])
        self.composio("gmail_reply", {"thread": "169eefc8138e68ca", "to": "a@example.com", "text": "Done"}, "GMAIL_REPLY_TO_THREAD", "ca_mail1",
                      {"recipient_email": "a@example.com", "thread_id": "169eefc8138e68ca", "message_body": "Done", "is_html": False,
                       "include_signature": False, "user_id": "me"}, {"response_data": sent}, out, ["To: a@example.com", "Done", "quotes the last message"])
        with mock.patch.dict(os.environ, {"TZ": "Asia/Kolkata"}):
            made = {"id": "abc123", "htmlLink": "https://www.google.com/calendar/event?eid=1", "status": "confirmed"}
            args = {"title": "Demo", "start": "2027-01-05T15:00+05:30", "end": "2027-01-05T15:30+05:30"}
            # only the times differ with the machine's own zone, so they are worked out the same way here
            a, b = (dt.datetime.fromisoformat(args[k]).astimezone().isoformat() for k in ("start", "end"))
            base = {"calendar_id": "primary", "summary": "Demo", "start_datetime": a, "end_datetime": b, "timezone": "Asia/Kolkata",
                    "create_meeting_room": False}
            out = {"created": True, "id": "abc123", "link": "https://www.google.com/calendar/event?eid=1"}
            self.composio("calendar_create", args, "GOOGLECALENDAR_CREATE_EVENT", "ca_cal1",
                          dict(base, exclude_organizer=True, send_updates="none"), {"response_data": made}, out, ["Title: Demo", "nobody is emailed"])
            self.composio("calendar_create", dict(args, guests="ravi@example.com", where="Office", about="Bring the deck"),
                          "GOOGLECALENDAR_CREATE_EVENT", "ca_cal1",
                          dict(base, exclude_organizer=False, send_updates="all", attendees=["ravi@example.com"], location="Office",
                               description="Bring the deck"), {"response_data": made}, dict(out, invited=["ravi@example.com"]),
                          ["ravi@example.com (Google emails", "Where: Office", "Bring the deck"])
        self.cfg["composio_user_id"] = "ankith"
        self.run_tool("gmail_send", to="a@example.com", subject="x", text="y")
        self.assertEqual(gateway.SENT[-1][3]["user_id"], "ankith")

    def test_slack(self):
        posted = {"ok": True, "channel": "C123ABC456", "ts": "1503435956.000247", "message": {"text": "Hi", "type": "message"}}
        for p, who in (("slack", "in your name"), ("slack_bot", "from the bot")):
            self.tables[p] = {"GET /api/chat.getPermalink": {"ok": True, "permalink": "https://x.slack.com/archives/C123ABC456/p1"}}
            out = {"posted": True, "channel": "C123ABC456", "ts": "1503435956.000247", "link": "https://x.slack.com/archives/C123ABC456/p1"}
            self.writes(p + "_post", {"channel": "C123ABC456", "text": "Hi <!here>", "thread": "1503435900.000100"}, "POST", "/api/chat.postMessage",
                        {"channel": "C123ABC456", "text": "Hi <!here>", "thread_ts": "1503435900.000100"}, posted, out,
                        ["C123ABC456", who, "reply to message 1503435900.000100", "Hi <!here>"])
            self.assertEqual(self.calls[-1]["query"], {"channel": "C123ABC456", "message_ts": "1503435956.000247"})
        # the message is posted even when its link cannot be found
        self.tables["slack"].pop("GET /api/chat.getPermalink")
        self.assertEqual(self.run_tool("slack_post", channel="#general", text="x"), {"posted": True, "channel": "C123ABC456", "ts": "1503435956.000247"})
        self.assertIn("direct message to person U0123", self.preview("slack_post", channel="U0123", text="x"))

    def test_notion(self):
        para = lambda t: {"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": c}} for c in t]}}
        self.writes("notion_create_page", {"parent": PAGE, "title": "Notes", "text": "One\nTwo"}, "POST", "/v1/pages",
                    {"parent": {"page_id": PAGE}, "properties": {"title": [{"text": {"content": "Notes"}}]}, "children": [para(["One"]), para(["Two"])]},
                    {"object": "page", "id": PAGE, "url": LINKED}, {"created": True, "id": PAGE, "url": LINKED},
                    [LINKED, "Title: Notes", "One\nTwo"], NV)
        self.writes("notion_append", {"page": PAGE, "text": "a" * 2500}, "PATCH", f"/v1/blocks/{PAGE}/children",
                    {"children": [para(["a" * 2000, "a" * 500])]}, {"object": "list", "results": [{"object": "block"}]},
                    {"added": True, "id": PAGE, "url": LINKED}, [LINKED, "a" * 2500], NV)

    def test_calendly(self):
        owner = "https://api.calendly.com/event_types/AAAAAAAAAAAAAAAA"
        self.writes("calendly_link", {"event_type": "AAAAAAAAAAAAAAAA"}, "POST", "/scheduling_links",
                    {"max_event_count": 1, "owner": owner, "owner_type": "EventType"},
                    {"resource": {"booking_url": "https://calendly.com/d/abcd-brv8/15-minute-meeting", "owner": owner, "owner_type": "EventType"}},
                    {"created": True, "link": "https://calendly.com/d/abcd-brv8/15-minute-meeting"}, ["AAAAAAAAAAAAAAAA", "one meeting"])

    def test_linear(self):
        from pk.tools import linear
        replies = {linear.TEAM: {"teams": {"nodes": [{"id": "team-uuid", "key": "ENG", "name": "Engineering"}]}},
                   linear.CREATE: {"issueCreate": {"success": True, "issue": {"identifier": "ENG-7", "url": "https://linear.app/x/issue/ENG-7"}}},
                   linear.COMMENT: {"commentCreate": {"success": True, "comment": {"id": "c1", "url": "https://linear.app/x/issue/ENG-7#comment-c1"}}}}
        asked = []

        def answer(provider, method, path, body=None, **kw):
            asked.append((provider, method, path, body))
            return {"data": replies[body["query"]]}
        p = self.preview("linear_create", team="eng", title="Fix login", text="It fails")
        self.assertTrue(all(s in p for s in ("eng", "Fix login", "It fails")))
        self.assertIn("ENG-7:\n\nDone", self.preview("linear_comment", issue="ENG-7", text="Done"))
        with mock.patch.object(gateway, "request", answer):
            self.assertEqual(self.run_tool("linear_create", team="eng", title="Fix login", text="It fails"),
                             {"created": True, "id": "ENG-7", "url": "https://linear.app/x/issue/ENG-7"})
            self.assertEqual(self.run_tool("linear_comment", issue="eng-7", text="Done"),
                             {"commented": True, "id": "c1", "url": "https://linear.app/x/issue/ENG-7#comment-c1"})
        self.assertEqual(asked, [("linear", "POST", "/graphql", {"query": q, "variables": v}) for q, v in (
            (linear.TEAM, {"key": "ENG"}), (linear.CREATE, {"input": {"teamId": "team-uuid", "title": "Fix login", "description": "It fails"}}),
            (linear.COMMENT, {"input": {"issueId": "ENG-7", "body": "Done"}}))])
        replies[linear.TEAM] = {"teams": {"nodes": []}}
        with mock.patch.object(gateway, "request", answer), self.assertRaisesRegex(RuntimeError, "no team OPS"):
            self.run_tool("linear_create", team="OPS", title="x")

    def test_asana(self):
        url = "https://app.asana.com/0/0/555"
        self.writes("asana_create", {"name": "Send deck", "text": "To Ravi", "due": "2027-01-31", "project": "777"}, "POST", "/api/1.0/tasks",
                    {"data": {"name": "Send deck", "notes": "To Ravi", "assignee": "me", "due_on": "2027-01-31", "projects": ["777"], "workspace": "12345"}},
                    {"data": {"gid": "555", "permalink_url": url}}, {"created": True, "id": "555", "url": url},
                    ["Send deck", "To Ravi", "Due: 2027-01-31", "Project: 777"])
        self.writes("asana_comment", {"task": "555", "text": "Done"}, "POST", "/api/1.0/tasks/555/stories", {"data": {"text": "Done"}},
                    {"data": {"gid": "888", "resource_type": "story"}}, {"commented": True, "id": "888", "task": "555"}, ["555", "Done"])
        # with no workspace chosen: the only one is used, and several are listed instead of guessed
        del self.cfg["asana_workspace"]
        self.tables["asana"]["GET /api/1.0/workspaces"] = {"data": [{"gid": "42", "name": "Home"}]}
        self.run_tool("asana_create", name="x")
        self.assertEqual(gateway.SENT[-1][3]["data"]["workspace"], "42")
        self.tables["asana"]["GET /api/1.0/workspaces"]["data"].append({"gid": "43", "name": "Work"})
        with self.assertRaisesRegex(RuntimeError, r"42 \(Home\), 43 \(Work\)"):
            self.run_tool("asana_create", name="x")

    def test_discord_and_pushover(self):
        ch = CFG["discord_channel"]
        self.tables["discord"] = {f"GET /api/v10/channels/{ch}": {"id": ch, "guild_id": "290926798626357999", "name": "general"}}
        c = self.writes("discord_post", {"text": "Hello @everyone"}, "POST", f"/api/v10/channels/{ch}/messages",
                        {"content": "Hello @everyone", "allowed_mentions": {"parse": []}}, {"id": "334385199974967042", "channel_id": ch},
                        {"posted": True, "id": "334385199974967042", "link": f"https://discord.com/channels/290926798626357999/{ch}/334385199974967042"},
                        [ch, "Hello @everyone"])
        self.assertTrue(c["headers"]["User-Agent"].startswith("DiscordBot ("))
        self.writes("pushover_notify", {"text": "Call Ravi"}, "POST", "/1/messages.json",
                    {"user": "u" * 30, "title": "Promise Keeper", "message": "Call Ravi"}, {"status": 1, "request": "647d2300"},
                    {"sent": True, "id": "647d2300"}, ["your own phone", "Call Ravi"])

    def test_plain_email_senders(self):
        args = {"to": "a@example.com, b@example.com", "cc": "c@example.com", "subject": "Hi", "text": "Hello"}
        shows = ["To: a@example.com, b@example.com", "Cc: c@example.com", "Subject: Hi", "\n\nHello", "me@example.com"]
        body = {"to": ["a@example.com", "b@example.com"], "cc": ["c@example.com"], "subject": "Hi", "text": "Hello"}
        self.writes("resend_send", args, "POST", "/emails", dict(body, **{"from": "Ankith <me@example.com>"}),
                    {"id": "49a3999c-0ce1-4ea6-ab68-afcd6dc2e794"}, {"sent": True, "id": "49a3999c-0ce1-4ea6-ab68-afcd6dc2e794"}, shows)
        self.writes("nightmail_send", args, "POST", "/v1/emails/send", dict(body, **{"from": "me@example.com"}),
                    {"id": "em_1", "status": "queued", "simulated": False, "screen": {"status": "passed"}}, {"status": "queued", "id": "em_1"}, shows)
        self.writes("postmark_send", dict(args, sender="other@example.com"), "POST", "/email",
                    {"From": "other@example.com", "To": "a@example.com, b@example.com", "Cc": "c@example.com", "Subject": "Hi", "TextBody": "Hello",
                     "MessageStream": "outbound"},
                    {"To": "a@example.com", "SubmittedAt": "2014-02-17T07:25:01.4178645-05:00", "MessageID": "0a129aee", "ErrorCode": 0, "Message": "OK"},
                    {"sent": True, "id": "0a129aee"}, shows[:4] + ["From: other@example.com"], {"Accept": "application/json"})

    def test_speech_is_saved_privately_and_sent_to_nobody(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.object(ledger, "HOME", home):
            self.tables["deepgram"] = {"POST /v1/speak": b"ID3mp3"}
            self.assertIn("Good morning", self.preview("deepgram_speak", text="Good morning"))
            r = self.run_tool("deepgram_speak", text="Good morning")
            self.assertEqual(gateway.SENT, [("deepgram", "POST", "/v1/speak", {"text": "Good morning"})])
            self.assertTrue(self.calls[-1]["raw"])
            self.assertEqual(self.calls[-1]["query"], {"model": "aura-2-thalia-en", "encoding": "mp3"})
            self.assertEqual(os.path.dirname(r["file"]), os.path.join(home, "audio"))
            self.assertEqual(stat.S_IMODE(os.stat(r["file"]).st_mode), 0o600)
            with open(r["file"], "rb") as f:
                self.assertEqual(f.read(), b"ID3mp3")

    def test_airtable_gitlab_pinecone(self):
        base, table = "appABCDEFGH", "tblABCDEFGH"
        self.writes("airtable_add", {"base": base, "table": table, "fields": '{"Name": "Ravi", "Amount": 500}'}, "POST", f"/v0/{base}/{table}",
                    {"records": [{"fields": {"Name": "Ravi", "Amount": 500}}]},
                    {"records": [{"id": "rec560UJdUtocSouk", "createdTime": "2022-09-12T21:03:48.000Z", "fields": {"Name": "Ravi"}}]},
                    {"created": True, "id": "rec560UJdUtocSouk", "link": f"https://airtable.com/{base}/{table}/rec560UJdUtocSouk"},
                    [base, table, "Name: Ravi", "Amount: 500"])
        self.writes("gitlab_comment", {"project": "grp/sub/proj", "issue": "#11", "text": "On it"}, "POST",
                    "/api/v4/projects/grp%2Fsub%2Fproj/issues/11/notes", {"body": "On it"}, {"id": 302, "body": "On it"},
                    {"commented": True, "id": 302, "link": "https://gitlab.com/grp/sub/proj/-/issues/11#note_302"}, ["grp/sub/proj#11", "On it"])
        self.tables["pinecone"] = {}
        with mock.patch("pk.tools.pinecone.uuid.uuid4", return_value=mock.Mock(hex="abc")):
            c = self.writes("pinecone_remember", {"text": "Ravi likes tea"}, "POST", "/indexes/promise-keeper/namespaces/__default__/documents/upsert",
                            {"documents": [{"_id": "abc", "chunk_text": "Ravi likes tea", "saved_on": dt.date.today().isoformat()}]},
                            {"upserted_count": 1}, {"saved": True, "id": "abc"}, ["promise-keeper", "Ravi likes tea"])
        self.assertEqual(c["headers"], {"X-Pinecone-Api-Version": "2026-10"})


class Reads(Base):
    def test_agentmail(self):
        m = {"inbox_id": "me@agentmail.to", "thread_id": "thr_1", "message_id": "<q1@example.com>", "labels": ["received"],
             "timestamp": "2026-12-30T10:00:00Z", "from": "Ravi <ravi@example.com>", "to": ["me@agentmail.to"], "subject": "Deck?",
             "preview": "Can you send", "size": 999, "headers": {"X": "noise"}}
        box = "/v0/inboxes/me%40agentmail.to"
        full = dict(m, text="x" * 5000, html="<p>x</p>", attachments=[{"attachment_id": "a", "filename": "a.pdf", "size": 1}])
        self.tables["agentmail"] = {
            "GET /v0/inboxes": {"count": 1, "inboxes": [{"pod_id": "p", "inbox_id": "me@agentmail.to", "email": "me@agentmail.to", "aliases": []}]},
            f"GET {box}/messages": {"messages": [m]}, f"GET {box}/messages/search": {"messages": [m, m]},
            f"GET {box}/messages/%3Cq1%40example.com%3E": full,
            f"GET {box}/threads/thr_1": {"thread_id": "thr_1", "subject": "Deck?", "message_count": 1, "messages": [dict(m, html="<b>Can</b> you<br>send")]}}
        self.assertEqual(self.run_tool("agentmail_inboxes"), [{"id": "me@agentmail.to", "email": "me@agentmail.to"}])
        row = {"id": "<q1@example.com>", "thread": "thr_1", "sender": "Ravi <ravi@example.com>", "to": ["me@agentmail.to"], "subject": "Deck?",
               "time": "2026-12-30T10:00:00Z", "preview": "Can you send"}
        self.assertEqual(self.run_tool("agentmail_search", inbox="me@agentmail.to"), [row])
        self.assertEqual(self.run_tool("agentmail_search", inbox="me@agentmail.to", query="deck", limit="2"), [row, row])
        self.assertEqual(self.calls[-1]["query"], {"q": "deck", "limit": 2})
        r = self.run_tool("agentmail_read_message", inbox="me@agentmail.to", message="<q1@example.com>")
        self.assertEqual(r["text"], "x" * 4000 + " ... [cut: first 4000 of 5000 characters]")
        self.assertEqual(r["files"], ["a.pdf"])
        self.assertNotIn("headers", r)
        t = self.run_tool("agentmail_read_thread", inbox="me@agentmail.to", thread="thr_1")
        self.assertEqual(t["messages"][0]["text"], "Can you\nsend")

    def test_gmail(self):
        run = "POST /api/v3.1/tools/execute/"
        data = base64.urlsafe_b64encode("Send it by Friday ✓".encode()).decode().rstrip("=")
        self.tables["composio"] = {
            run + "GMAIL_FETCH_EMAILS": {"successful": True, "error": None, "data": {"nextPageToken": "x", "messages": [
                {"messageId": "19b11732c1b578fd", "threadId": "169eefc8138e68ca", "sender": "ravi@example.com", "to": "me@example.com",
                 "subject": "Deck", "messageTimestamp": "2026-12-30T10:00:00Z", "labelIds": ["UNREAD"], "attachmentList": [], "payload": None}]}},
            run + "GMAIL_FETCH_MESSAGE_BY_MESSAGE_ID": {"successful": True, "data": {
                "id": "19b11732c1b578fd", "threadId": "169eefc8138e68ca", "snippet": "Send it", "payload": {
                    "mimeType": "multipart/alternative", "headers": [{"name": "From", "value": "ravi@example.com"}, {"name": "Subject", "value": "Deck"}],
                    "parts": [{"mimeType": "text/html", "body": {"data": "PGI-aHRtbDwvYj4"}}, {"mimeType": "text/plain", "body": {"data": data}}]}}}}
        self.assertEqual(self.run_tool("gmail_search", query="from:ravi"), [
            {"id": "19b11732c1b578fd", "thread": "169eefc8138e68ca", "sender": "ravi@example.com", "to": "me@example.com", "subject": "Deck",
             "time": "2026-12-30T10:00:00Z", "labels": ["UNREAD"]}])
        self.assertEqual(gateway.SENT[-1][3]["arguments"]["max_results"], 10)
        self.assertEqual(self.run_tool("gmail_read", message="19b11732c1b578fd"), {
            "id": "19b11732c1b578fd", "thread": "169eefc8138e68ca", "sender": "ravi@example.com", "subject": "Deck", "text": "Send it by Friday ✓"})

    def test_calendar(self):
        self.tables["composio"] = {"POST /api/v3.1/tools/execute/GOOGLECALENDAR_EVENTS_LIST": {"successful": True, "data": {"items": [
            {"kind": "calendar#event", "etag": "1", "id": "e1", "summary": "Demo", "start": {"dateTime": "2027-01-05T15:00:00+05:30"},
             "end": {"dateTime": "2027-01-05T15:30:00+05:30"}, "htmlLink": "https://cal/e1", "attendees": [{"email": "r@example.com", "self": False}]},
            {"id": "e2", "summary": "Holiday", "start": {"date": "2027-01-06"}, "end": {"date": "2027-01-07"}}]}}}
        self.assertEqual(self.run_tool("calendar_events", start="2027-01-05", end="2027-01-06"), [
            {"id": "e1", "title": "Demo", "start": "2027-01-05T15:00:00+05:30", "end": "2027-01-05T15:30:00+05:30", "link": "https://cal/e1",
             "people": ["r@example.com"]}, {"id": "e2", "title": "Holiday", "start": "2027-01-06", "end": "2027-01-07"}])
        a = gateway.SENT[-1][3]["arguments"]
        self.assertTrue(a["timeMin"].startswith("2027-01-05T00:00:00") and a["timeMax"].startswith("2027-01-07T00:00:00"))
        self.assertRegex(a["timeMin"], r"[+-]\d\d:\d\d$")
        self.assertEqual((a["orderBy"], a["singleEvents"], a["maxResults"]), ("startTime", True, 10))
        self.run_tool("calendar_events")
        a = gateway.SENT[-1][3]["arguments"]
        self.assertEqual(dt.datetime.fromisoformat(a["timeMax"]) - dt.datetime.fromisoformat(a["timeMin"]), dt.timedelta(days=7))

    def test_slack(self):
        table = {"GET /api/conversations.list": {"ok": True, "response_metadata": {"next_cursor": ""}, "channels": [
                     {"id": "C012AB3CD", "name": "general-chat", "purpose": {"value": "Everyone"}}, {"id": "C2", "name": "ravi", "purpose": {"value": ""}}]},
                 "GET /api/users.list": {"ok": True, "members": [
                     {"id": "W012A3CDE", "name": "ravi.k", "deleted": False, "profile": {"real_name": "Ravi Kumar", "email": "r@example.com", "title": "Sales"}},
                     {"id": "W1", "name": "ravi.old", "deleted": True, "profile": {}}]},
                 "GET /api/conversations.history": {"ok": True, "messages": [
                     {"type": "message", "user": "W012A3CDE", "text": "I will send it", "ts": "1512085950.000216", "blocks": [1]}]}}
        for p in ("slack", "slack_bot"):
            self.tables[p] = table
            self.assertEqual(self.run_tool(p + "_find", name="#ravi"), [{"kind": "channel", "id": "C2", "name": "ravi"},
                                                                       {"kind": "person", "id": "W012A3CDE", "name": "Ravi Kumar", "title": "Sales"}])
            self.assertEqual(self.run_tool(p + "_read", channel="C012AB3CD", limit="5"),
                             [{"sender": "W012A3CDE", "text": "I will send it", "ts": "1512085950.000216"}])
            self.assertEqual(self.calls[-1]["query"], {"channel": "C012AB3CD", "limit": 5})
        table["GET /api/conversations.list"]["response_metadata"]["next_cursor"] = "more"  # a cursor that never ends
        before = len(gateway.SENT)
        self.run_tool("slack_find", name="nobody")
        self.assertEqual(len(gateway.SENT) - before, 6)
        table["GET /api/search.messages"] = {"ok": True, "messages": {"total": 1, "matches": [
            {"channel": {"id": "C1", "name": "general"}, "permalink": "https://x.slack.com/p1", "text": "42", "ts": "1.2", "user": "U1", "username": "ravi"}]}}
        self.assertEqual(self.run_tool("slack_search", query="42"), [
            {"sender": "ravi", "channel": "general", "channel_id": "C1", "text": "42", "ts": "1.2", "link": "https://x.slack.com/p1"}])

    def test_notion(self):
        self.tables["notion"] = {
            "POST /v1/search": {"object": "list", "results": [{"object": "page", "id": PAGE, "url": LINKED, "last_edited_time": "2026-12-01T00:00:00.000Z",
                                                               "properties": {"Name": {"id": "title", "type": "title", "title": [{"plain_text": "Road"}, {"plain_text": "map"}]}}}]},
            f"GET /v1/pages/{PAGE}/markdown": {"object": "page_markdown", "id": PAGE, "markdown": "# Plan\nShip", "truncated": False, "unknown_block_ids": []}}
        self.assertEqual(self.run_tool("notion_search", query="road"), [{"id": PAGE, "title": "Roadmap", "url": LINKED, "edited": "2026-12-01T00:00:00.000Z"}])
        self.assertEqual(gateway.SENT[-1][3], {"query": "road", "page_size": 10, "filter": {"property": "object", "value": "page"}})
        self.assertEqual(self.run_tool("notion_read", page=PAGE), {"id": PAGE, "url": LINKED, "text": "# Plan\nShip"})
        self.assertEqual(self.calls[-1], {"headers": NV, "query": {"markdown_version": "v2"}, "raw": False})

    def test_calendly(self):
        me = "https://api.calendly.com/users/AAAAAAAAAAAAAAAA"
        self.tables["calendly"] = {
            "GET /users/me": {"resource": {"uri": me}},
            "GET /event_types": {"collection": [{"uri": "https://api.calendly.com/event_types/ET1", "name": "15 min", "duration": 15,
                                                 "scheduling_url": "https://calendly.com/a/15", "description_plain": None, "color": "#fff"}]},
            "GET /scheduled_events": {"collection": [{"uri": "https://api.calendly.com/scheduled_events/EV1", "name": "15 Minute Meeting", "status": "active",
                                                      "start_time": "2027-01-05T10:00:00Z", "end_time": "2027-01-05T10:15:00Z",
                                                      "location": {"type": "physical", "location": "Office"}}]},
            "GET /scheduled_events/EV12/invitees": {"collection": [{"name": "Ravi", "email": "r@example.com", "status": "active", "timezone": "Asia/Kolkata",
                                                                    "cancel_url": "https://secret", "reschedule_url": "https://secret",
                                                                    "questions_and_answers": [{"question": "Topic?", "answer": "Deck", "position": 0}]}]}}
        self.assertEqual(self.run_tool("calendly_event_types"), [{"id": "ET1", "name": "15 min", "minutes": 15, "link": "https://calendly.com/a/15"}])
        self.assertEqual(self.calls[-1]["query"], {"user": me, "active": "true", "count": 10})
        self.assertEqual(self.run_tool("calendly_meetings"), [{"id": "EV1", "name": "15 Minute Meeting", "start": "2027-01-05T10:00:00Z",
                                                              "end": "2027-01-05T10:15:00Z", "where": "Office"}])
        self.assertEqual(self.calls[-1]["query"]["sort"], "start_time:asc")
        self.assertEqual(self.run_tool("calendly_invitees", meeting="EV12"), [
            {"name": "Ravi", "email": "r@example.com", "status": "active", "timezone": "Asia/Kolkata", "answers": [{"question": "Topic?", "answer": "Deck"}]}])

    def test_the_three_searches_share_one_shape(self):
        want = [{"title": "Messi", "url": "https://example.com/m", "snippet": "A player"}]
        self.tables.update({
            "tavily": {"POST /search": {"query": "q", "results": [{"title": "Messi", "url": "https://example.com/m", "content": "A player", "score": 0.8}]}},
            "exa": {"POST /search": {"requestId": "r", "results": [{"id": "x", "title": "Messi", "url": "https://example.com/m", "highlights": ["A player"]}]}},
            "linkup": {"POST /v1/search": {"results": [{"type": "text", "name": "Messi", "url": "https://example.com/m", "content": "A player"}]}}})
        for name, limit, body in (("tavily_search", 20, {"query": "q", "max_results": 20, "search_depth": "basic"}),
                                  ("exa_search", 50, {"query": "q", "numResults": 50, "type": "auto", "contents": {"highlights": True}}),
                                  ("linkup_search", 20, {"q": "q", "depth": "fast", "outputType": "searchResults", "maxResults": 20})):
            self.assertEqual(self.run_tool(name, query="q", limit="50"), want)
            self.assertEqual(gateway.SENT[-1][3], body)

    def test_firecrawl(self):
        self.tables["firecrawl"] = {"POST /v2/scrape": {"success": True, "data": {"markdown": "# Hi", "metadata": {
            "title": "Hi", "sourceURL": "https://example.com/", "statusCode": 200, "ogImage": "x"}}}}
        self.assertEqual(self.run_tool("firecrawl_read", url="https://example.com"), {"title": "Hi", "url": "https://example.com/", "text": "# Hi"})
        self.assertEqual(gateway.SENT[-1][3], {"url": "https://example.com", "formats": ["markdown"], "onlyMainContent": True})

    def test_linear_and_asana(self):
        self.tables["linear"] = {"POST /graphql": {"data": {"searchIssues": {"nodes": [
            {"identifier": "ENG-1", "title": "Login", "description": None, "url": "https://linear.app/x/issue/ENG-1", "dueDate": "2027-01-10",
             "state": {"name": "Todo"}, "assignee": None, "team": {"key": "ENG"}}]}}}}
        self.assertEqual(self.run_tool("linear_find", query="login"), [
            {"id": "ENG-1", "title": "Login", "state": "Todo", "team": "ENG", "due": "2027-01-10", "url": "https://linear.app/x/issue/ENG-1"}])
        self.assertEqual(gateway.SENT[-1][3]["variables"], {"term": "login", "first": 10})
        self.tables["asana"] = {"GET /api/1.0/workspaces/12345/typeahead": {"data": [
            {"gid": "555", "resource_type": "task", "name": "Send deck", "completed": False, "due_on": None, "assignee": {"gid": "1", "name": "Ankith"},
             "permalink_url": "https://app.asana.com/0/0/555"}]}}
        self.assertEqual(self.run_tool("asana_find", query="deck"), [
            {"id": "555", "name": "Send deck", "done": False, "assignee": "Ankith", "url": "https://app.asana.com/0/0/555"}])
        self.assertEqual((self.calls[-1]["query"]["resource_type"], self.calls[-1]["query"]["count"]), ("task", 10))

    def test_weather(self):
        day = lambda t, code: {"time": t, "values": {"temperatureMin": -5.6, "temperatureMax": -1.7, "precipitationProbabilityMax": 100,
                                                     "rainAccumulationSum": 0, "weatherCodeMax": code, "windSpeedMax": 7.8, "uvIndexMax": 1}}
        ny = {"timelines": {"daily": [day("2025-02-08T11:00:00Z", 5100), day("2025-02-09T11:00:00Z", 1001)]},
              "location": {"lat": 43.15, "lon": -75.84, "name": "New York, United States"}}
        self.tables["tomorrow_io"] = {"GET /v4/weather/forecast": ny}
        self.assertEqual(self.run_tool("weather_forecast", place="new york", day="2025-02-08"), {
            "place": "New York, United States", "day": "2025-02-08", "sky": "Light Snow", "low_c": -5.6, "high_c": -1.7, "rain_chance_percent": 100,
            "rain_mm": 0, "wind_max_m_s": 7.8})
        self.assertEqual(self.calls[-1]["query"], {"location": "new york", "timesteps": "1d", "units": "metric"})
        with self.assertRaisesRegex(RuntimeError, "only 2025-02-08 to 2025-02-09"):
            self.run_tool("weather_forecast", place="new york", day="2025-02-20")
        # in Tokyo 6 in the morning is still the day before in UTC
        self.tables["tomorrow_io"]["GET /v4/weather/forecast"] = {"timelines": {"daily": [day("2025-02-07T21:00:00Z", 1000)]}, "location": {"lon": 139.7, "name": "Tokyo"}}
        self.assertEqual(self.run_tool("weather_forecast", place="tokyo", day="2025-02-08")["sky"], "Clear, Sunny")

    def test_transcribe(self):
        self.tables["deepgram"] = {"POST /v1/listen": {"metadata": {"duration": 25.9, "sha256": "x"}, "results": {"channels": [
            {"detected_language": "en", "alternatives": [{"confidence": 0.98, "transcript": "Yeah, as much as", "words": [{"word": "yeah"}]}]}]}}}
        self.assertEqual(self.run_tool("deepgram_transcribe", url="https://example.com/a.wav"),
                         {"text": "Yeah, as much as", "language": "en", "seconds": 26, "confidence": 0.98})
        self.assertEqual(gateway.SENT[-1][3], {"url": "https://example.com/a.wav"})
        self.assertEqual(self.calls[-1]["query"], {"model": "nova-3-general", "smart_format": "true", "detect_language": "true"})
        self.run_tool("deepgram_transcribe", url="https://example.com/a.wav", language="hi")
        self.assertEqual(self.calls[-1]["query"], {"model": "nova-3-general", "smart_format": "true", "language": "hi"})

    def test_airtable(self):
        base, table = "appABCDEFGH", "tblABCDEFGH"
        self.tables["airtable"] = {
            "GET /v0/meta/bases": {"bases": [{"id": base, "name": "Sales", "permissionLevel": "create"}]},
            f"GET /v0/meta/bases/{base}/tables": {"tables": [{"id": table, "name": "Leads", "fields": [{"id": "f", "name": "Name", "type": "singleLineText"}], "views": []}]},
            f"GET /v0/{base}/{table}": {"records": [{"id": "rec1", "createdTime": "x", "fields": {
                "Name": "Ravi", "Paid": False, "File": [{"id": "att", "filename": "a.pdf", "url": "https://expires", "size": 1}]}}]}}
        self.assertEqual(self.run_tool("airtable_tables"), [{"id": base, "name": "Sales"}])
        self.assertEqual(self.run_tool("airtable_tables", base=base), [{"id": table, "name": "Leads", "fields": ["Name (singleLineText)"]}])
        self.assertEqual(self.run_tool("airtable_find", base=base, table=table, field="Name", text='Ra") & {Secret} & ("\\', limit="5"), [
            {"id": "rec1", "link": f"https://airtable.com/{base}/{table}/rec1", "fields": {"Name": "Ravi", "Paid": False, "File": ["a.pdf"]}}])
        self.assertEqual(self.calls[-1]["query"], {"maxRecords": 5, "pageSize": 5, "filterByFormula":
                                                   'FIND(LOWER("Ra\\") & {Secret} & (\\"\\\\"), LOWER({Name} & ""))'})

    def test_gitlab_and_pinecone(self):
        path = "/api/v4/projects/grp%2Fproj/issues/1"
        self.tables["gitlab"] = {
            f"GET {path}": {"id": 41, "iid": 1, "title": "Ut commodi", "description": "Omnis", "state": "closed", "author": {"username": "root", "id": 1},
                            "assignees": [{"username": "lennie"}], "labels": [], "web_url": "https://gitlab.com/grp/proj/-/issues/1", "upvotes": 4},
            f"GET {path}/notes": [{"id": 302, "body": "Closed", "system": True}, {"id": 303, "body": "Thanks", "author": {"username": "root"},
                                                                                  "created_at": "2013-10-02T09:22:45Z", "system": False}]}
        self.assertEqual(self.run_tool("gitlab_issue", project="grp/proj", issue="1"), {
            "title": "Ut commodi", "state": "closed", "author": "root", "assignees": ["lennie"], "text": "Omnis",
            "url": "https://gitlab.com/grp/proj/-/issues/1", "newest_comments": [{"author": "root", "time": "2013-10-02T09:22:45Z", "text": "Thanks"}]})
        self.tables["pinecone"] = {"POST /indexes/notes/namespaces/__default__/documents/search": {
            "matches": [{"_id": "1", "_score": 0.87, "chunk_text": "Ravi likes tea", "saved_on": "2026-12-30"}], "usage": {"embed_total_tokens": 9}}}
        self.cfg["pinecone_index"] = "notes"
        self.assertEqual(self.run_tool("pinecone_recall", query="drinks", limit="3"), [{"id": "1", "text": "Ravi likes tea", "saved_on": "2026-12-30", "score": 0.87}])
        self.assertEqual(gateway.SENT[-1][3], {"top_k": 3, "include_fields": ["chunk_text", "saved_on"],
                                               "score_by": [{"type": "embed", "fields": ["chunk_text"], "query": "drinks"}]})


class Docs(Base):
    def test_the_connector_table_lists_every_tool_and_claims_no_live_test(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "CONNECTORS.md")) as f:
            text = f.read()
        for t in self.tools.values():
            if t.provider in MINE:
                self.assertIn(f"`{t.name}`", text)
        rows = [r for r in text.splitlines() if re.match(r"\| `", r) and r.count("|") == 7]
        self.assertEqual(len(rows), len(MINE))
        self.assertTrue(all(r.rstrip().endswith("| no |") for r in rows))
        self.assertIsInstance(json.loads(re.search(r"```json\n(.*?)```", text, re.S).group(1)), dict)


if __name__ == "__main__":
    unittest.main()
