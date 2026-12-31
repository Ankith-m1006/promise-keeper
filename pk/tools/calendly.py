"""Calendly: the owner's event types and booked meetings. https://developer.calendly.com/api-docs"""
import datetime as dt

from . import tool
from ._util import LIMIT, call, count, cut, one, seg, tidy

API = "https://api.calendly.com"
ID = r"[A-Za-z0-9-]{4,64}"


def _me():
    return (call("calendly", "GET", "/users/me").get("resource") or {}).get("uri") or ""


def _id(uri):
    return (uri or "").rstrip("/").rsplit("/", 1)[-1]


@tool("calendly", "read", "List the owner's active Calendly event types (the kinds of meeting people can book).", {"limit": LIMIT}, ["limit"])
def calendly_event_types(limit=""):
    n = count(limit)
    r = call("calendly", "GET", "/event_types", query={"user": _me(), "active": "true", "count": n})
    return [tidy(id=_id(e.get("uri")), name=e.get("name"), minutes=e.get("duration"), link=e.get("scheduling_url"),
                 about=cut(e.get("description_plain"), 300)) for e in (r.get("collection") or [])[:n]]


@tool("calendly", "read", "List the owner's upcoming Calendly meetings, soonest first.", {"limit": LIMIT}, ["limit"])
def calendly_meetings(limit=""):
    n = count(limit)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = call("calendly", "GET", "/scheduled_events", query={"user": _me(), "status": "active", "sort": "start_time:asc",
                                                            "min_start_time": now, "count": n})
    return [tidy(id=_id(e.get("uri")), name=e.get("name"), start=e.get("start_time"), end=e.get("end_time"),
                 where=(e.get("location") or {}).get("join_url") or (e.get("location") or {}).get("location"))
            for e in (r.get("collection") or [])[:n]]


@tool("calendly", "read", "See who booked one Calendly meeting and what they answered.", {"meeting": "Meeting id from calendly_meetings"})
def calendly_invitees(meeting):
    r = call("calendly", "GET", f"/scheduled_events/{seg(meeting, 'meeting', ID)}/invitees", query={"count": 10})
    # the reply also has private cancel and reschedule links, which are left out on purpose
    return [tidy(name=i.get("name"), email=i.get("email"), status=i.get("status"), timezone=i.get("timezone"),
                 answers=[{"question": cut(q.get("question"), 200), "answer": cut(q.get("answer"), 500)}
                          for q in i.get("questions_and_answers") or []]) for i in (r.get("collection") or [])[:10]]


@tool("calendly", "write", "Make a Calendly link that can be used once to book the owner, to give to one person.",
      {"event_type": "Event type id from calendly_event_types"},
      preview=lambda a: f"Create a single-use Calendly booking link for event type {one(a['event_type'].strip())}. "
      "Anyone who has the link can book one meeting with you. Nothing is sent to anyone.")
def calendly_link(event_type):
    r = call("calendly", "POST", "/scheduling_links", {
        "max_event_count": 1, "owner": f"{API}/event_types/{seg(event_type, 'event_type', ID)}", "owner_type": "EventType"})
    return {"created": True, "link": (r.get("resource") or {}).get("booking_url")}
