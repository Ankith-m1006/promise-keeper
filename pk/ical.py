"""Add to calendar: an RFC 5545 .ics file for one promise, or a feed of every open promise with a date.

Each promise becomes an all-day event on its due date, with the exact words and the link in the notes,
and an alarm at 09:00 that morning. Standard library only.
"""
import datetime as dt

from . import ledger

PRODID = "-//Promise Keeper//EN"


def escape(text):
    """TEXT escaping (RFC 5545 3.3.11): backslash, semicolon, comma and newlines."""
    t = str(text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return t.replace("\r\n", "\\n").replace("\r", "\\n").replace("\n", "\\n")


def fold(line):
    """Fold a content line at 75 octets (RFC 5545 3.1), never splitting a UTF-8 character."""
    out, cur, size, limit = [], "", 0, 75
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > limit:
            out.append(cur)
            cur, size, limit = " ", 1, 75  # the leading space counts toward the next line's 75
        cur += ch
        size += n
    out.append(cur)
    return "\r\n".join(out)


def summary(p):
    if p["direction"] == "mine":
        return f"Promise: {p['what']} (to {ledger.who(p)})"
    return f"{p['person']} promised: {p['what']}"


def event(p, stamp=None):
    """The VEVENT lines for one promise, or [] if it has no due date."""
    if not p.get("due"):
        return []
    day = dt.date.fromisoformat(p["due"])
    stamp = stamp or dt.datetime.now(dt.timezone.utc)
    notes = f"\"{p.get('quote', '')}\""
    if p.get("sent"):
        notes += f"\nSaid {p['sent']}."
    if p.get("link"):
        notes += f"\n{p['link']}"
    lines = [
        "BEGIN:VEVENT",
        f"UID:promise-{p['id']}@promise-keeper",
        f"DTSTAMP:{stamp.strftime('%Y%m%dT%H%M%SZ')}",
        f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
        f"DTEND;VALUE=DATE:{(day + dt.timedelta(days=1)).strftime('%Y%m%d')}",
        f"SUMMARY:{escape(summary(p))}",
        f"DESCRIPTION:{escape(notes)}",
        "TRANSP:TRANSPARENT",
    ]
    if p.get("link"):
        lines.append(f"URL:{p['link']}")
    lines += [
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{escape(summary(p))}",
        "TRIGGER;RELATED=START:PT9H",  # the event starts at local midnight, so this rings at 09:00 that day
        "END:VALARM",
        "END:VEVENT",
    ]
    return lines


def calendar(promises, stamp=None, name="Promise Keeper"):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{escape(name)}"]
    for p in promises:
        lines += event(p, stamp)
    lines.append("END:VCALENDAR")
    return "".join(fold(x) + "\r\n" for x in lines)


def one(p, stamp=None):
    return calendar([p], stamp)


def feed(items, stamp=None):
    """Every open promise that has a due date."""
    return calendar([p for p in items if p["status"] == "open" and p.get("due")], stamp)
