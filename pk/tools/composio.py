"""The owner's own Gmail and Google Calendar, through Composio's tool execution API.

The connector forwards v3.1 only: one named Composio tool, run with one connected account. In config.json the owner sets:
  composio_gmail_account     the ca_... id of the Gmail account connected in Composio
  composio_calendar_account  the ca_... id of the Google Calendar account
  composio_user_id           only if Composio asks which user those accounts belong to
https://docs.composio.dev/toolkits/gmail and https://docs.composio.dev/toolkits/googlecalendar
"""
import base64
import datetime as dt
import os
import re

from . import tool
from ._util import LIMIT, call, count, cut, fail, header, mail_preview, moment, one, people, plain, setting, shown, someone, tidy

NAME = {"gmail": "Gmail", "calendar": "Google Calendar"}


def _run(app, slug, arguments):
    account = setting(f"composio_{app}_account")
    if not re.fullmatch(r"ca_[\w-]+", account):
        raise ValueError(f"{NAME[app]} is not set up: put its Composio connected account id (ca_...) in config.json "
                         f"as composio_{app}_account")
    body = {"connected_account_id": account, "arguments": arguments, "version": "latest"}
    if setting("composio_user_id"):
        body["user_id"] = setting("composio_user_id")
    r = call("composio", "POST", f"/api/v3.1/tools/execute/{slug}", body)
    if not r.get("successful"):  # a tool that failed still answers 200
        raise fail("composio", f"{NAME[app]} said no: {r.get('error') or 'no reason given'}")
    data = r.get("data") if isinstance(r.get("data"), dict) else {}
    return data["response_data"] if isinstance(data.get("response_data"), dict) else data


def _body(part):
    """The text of a Gmail payload: the first text/plain part, else the first text/html one. Both are base64url."""
    parts, found = [part or {}], {}
    while parts:
        p = parts.pop(0)
        data, kind = (p.get("body") or {}).get("data"), p.get("mimeType")
        if data and kind in ("text/plain", "text/html") and kind not in found:
            try:
                found[kind] = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")
            except ValueError:
                pass
        parts += p.get("parts") or []
    return found.get("text/plain") or plain(found.get("text/html"))


def _mail(m, full=False):
    # Composio's docs name messageId, threadId and messageTimestamp; the Gmail names are read too in case it passes them through
    heads = {(h.get("name") or "").lower(): h.get("value") for h in (m.get("payload") or {}).get("headers") or []}
    preview = m.get("preview")
    snippet = m.get("snippet") or (preview.get("body") if isinstance(preview, dict) else preview)
    row = tidy(id=m.get("messageId") or m.get("id"), thread=m.get("threadId"), sender=m.get("sender") or heads.get("from"),
               to=m.get("to") or m.get("recipient") or heads.get("to"), subject=m.get("subject") or heads.get("subject"),
               time=m.get("messageTimestamp") or heads.get("date"), labels=m.get("labelIds"))
    if full:
        row["text"] = cut(m.get("messageText") or _body(m.get("payload")) or snippet)
    elif snippet:
        row["preview"] = cut(snippet, 300)
    return row


def _hex(value, what):
    if not re.fullmatch(r"[0-9a-fA-F]{6,32}", value.strip()):
        raise ValueError(f"{what} must be a Gmail {what} id from gmail_search")
    return value.strip()


@tool("composio", "read", "Search the owner's own Gmail, for example from:ravi newer_than:7d or subject:invoice is:unread.",
      {"query": "A Gmail search, as typed in the Gmail search box", "limit": LIMIT}, ["limit"])
def gmail_search(query, limit=""):
    n = count(limit)
    r = _run("gmail", "GMAIL_FETCH_EMAILS", {"query": query, "max_results": n, "user_id": "me", "verbose": False,
                                             "include_payload": False, "include_spam_trash": False})
    return [_mail(m) for m in (r.get("messages") or [])[:n]]


@tool("composio", "read", "Read one email from the owner's Gmail in full.", {"message": "Message id from gmail_search"})
def gmail_read(message):
    return _mail(_run("gmail", "GMAIL_FETCH_MESSAGE_BY_MESSAGE_ID", {"message_id": _hex(message, "message"), "user_id": "me",
                                                                     "format": "full"}), full=True)


def _to(to, cc):
    who = someone(to)
    return tidy(recipient_email=who[0], extra_recipients=who[1:], cc=people(cc, "cc"))


def _sent(r):
    return tidy(sent=True, id=r.get("id") or r.get("messageId"), thread=r.get("threadId"))


# include_signature is off in both, so what is sent is exactly what the owner approved
@tool("composio", "write", "Send a new email from the owner's own Gmail address.",
      {"to": "Email addresses, comma separated", "subject": "Subject line", "text": "The email, exactly as it will be sent",
       "cc": "Email addresses to copy"}, ["cc"], preview=lambda a: mail_preview("Gmail", a, "your own Gmail address"))
def gmail_send(to, subject, text, cc=""):
    return _sent(_run("gmail", "GMAIL_SEND_EMAIL", dict(_to(to, cc), subject=header(subject), body=text, is_html=False,
                                                        include_signature=False, user_id="me")))


@tool("composio", "write", "Reply in an existing Gmail conversation, from the owner's own address.",
      {"thread": "Thread id from gmail_search", "to": "Who gets the reply, comma separated",
       "text": "The reply, exactly as it will be sent", "cc": "Email addresses to copy"}, ["cc"],
      preview=lambda a: f"Reply in Gmail conversation {one(a['thread'])}\n"
      + mail_preview("Gmail", a, "your own Gmail address", subject=False)
      + "\n\n[Below this, Gmail quotes the last message of the conversation]")
def gmail_reply(thread, to, text, cc=""):
    return _sent(_run("gmail", "GMAIL_REPLY_TO_THREAD", dict(_to(to, cc), thread_id=_hex(thread, "thread"), message_body=text,
                                                             is_html=False, include_signature=False, user_id="me")))


def _zone():
    return os.environ.get("TZ") or "UTC"


def _when(t):
    return (t or {}).get("dateTime") or (t or {}).get("date")


@tool("composio", "read", "List the owner's Google Calendar events between two dates (the next 7 days if none are given).",
      {"start": "First day or time, like 2027-01-31 or 2027-01-31T15:00", "end": "Last day (included) or time",
       "query": "Only events with these words", "limit": LIMIT}, ["start", "end", "query", "limit"])
def calendar_events(start="", end="", query="", limit=""):
    n = count(limit)
    a = moment(start, "start") if start.strip() else dt.datetime.now().astimezone().replace(microsecond=0)
    b = moment(end, "end", end=True) if end.strip() else a + dt.timedelta(days=7)
    if b <= a:
        raise ValueError("end must be after start")
    r = _run("calendar", "GOOGLECALENDAR_EVENTS_LIST", dict(
        tidy(query=query.strip()), calendarId="primary", timeMin=a.isoformat(), timeMax=b.isoformat(), singleEvents=True,
        orderBy="startTime", maxResults=n, timeZone=_zone()))
    return [tidy(id=e.get("id"), title=e.get("summary"), start=_when(e.get("start")), end=_when(e.get("end")),
                 where=e.get("location"), about=cut(plain(e.get("description")), 500), link=e.get("htmlLink"),
                 people=[p.get("email") for p in (e.get("attendees") or [])[:10]]) for e in (r.get("items") or [])[:n]]


def _span(start, end):
    if len(start.strip()) == 10 or len(end.strip()) == 10:
        raise ValueError("start and end need a time, like 2027-01-31T15:00")
    a, b = moment(start, "start"), moment(end, "end")
    if b <= a:
        raise ValueError("end must be after start")
    return a, b


def _event_preview(a):
    guests = a.get("guests", "").strip()
    lines = ["New event in your Google Calendar", "Title: " + shown(header, a["title"], "title"), "When: " + shown(
        lambda: " to ".join(t.strftime("%a %d %b %Y %H:%M") for t in _span(a["start"], a["end"])) + f" ({_zone()})")]
    lines.append("Guests: " + (shown(lambda: ", ".join(people(guests, "guests"))) + " (Google emails each of them an invitation)"
                               if guests else "none, nobody is emailed"))
    if a.get("where", "").strip():
        lines.append("Where: " + one(a["where"].strip()))
    return "\n".join(lines) + ("\n\n" + a["about"] if a.get("about", "").strip() else "")


@tool("composio", "write", "Add an event to the owner's Google Calendar, inviting guests if any are given.",
      {"title": "Event title", "start": "Start, like 2027-01-31T15:00", "end": "End, like 2027-01-31T15:30",
       "guests": "Email addresses to invite, comma separated", "where": "Place or meeting link", "about": "Notes in the event"},
      ["guests", "where", "about"], preview=_event_preview)
def calendar_create(title, start, end, guests="", where="", about=""):
    a, b = _span(start, end)
    who = people(guests, "guests")
    # Composio's defaults would add a Meet link and email people; both are set so the event is what the preview says
    r = _run("calendar", "GOOGLECALENDAR_CREATE_EVENT", dict(
        tidy(attendees=who, location=where.strip(), description=about), calendar_id="primary", summary=header(title, "title"),
        start_datetime=a.isoformat(), end_datetime=b.isoformat(), timezone=_zone(), create_meeting_room=False,
        exclude_organizer=not who, send_updates="all" if who else "none"))
    return tidy(created=True, id=r.get("id"), link=r.get("htmlLink"), invited=who)
