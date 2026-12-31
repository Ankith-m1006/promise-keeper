"""The owner's own promise list. Looking is "read"; changing it is "own": it runs without asking, and is logged."""
import datetime as dt
import re
import uuid

from . import tool
from .. import ledger

SHOW = ("id", "person", "what", "quote", "due", "due_words", "due_time", "status", "source", "subject", "link", "sent",
        "closed", "kept_link")


def show(p):
    d = {k: p[k] for k in SHOW if p.get(k)}
    d["person"] = ledger.who(p)
    d["direction"] = "mine (the owner promised this)" if p["direction"] == "mine" else "to_me (promised to the owner)"
    return d


def _get(items, pid):
    p = next((x for x in items if x["id"] == pid), None)
    if not p:
        raise ValueError(f"no promise has id {pid}")
    return p


@tool("self", "read", "List the owner's promises, soonest first: what the owner owes people, and what people owe the owner.",
      {"which": "open (default), late, week (open and due in the next 7 days, or late), closed, or all",
       "about": "Only those that mention this person or thing"}, optional=["which", "about"])
def promises_list(which="open", about=""):
    items, today = ledger.load(), dt.date.today()
    week = (today + dt.timedelta(days=7)).isoformat()
    keep = {"open": lambda p: p["status"] == "open",
            "late": lambda p: p["status"] == "open" and (p.get("due") or "9") < today.isoformat(),
            "week": lambda p: p["status"] == "open" and (p.get("due") or "9") <= week,
            "closed": lambda p: p["status"] != "open",
            "all": lambda p: True}.get(which.strip().lower() or "open")
    if not keep:
        raise ValueError("which must be open, late, week, closed or all")
    words = about.lower().split()
    hits = [p for p in items if keep(p) and all(
        w in f"{p['person']} {' '.join(p.get('also') or [])} {p['what']} {p.get('subject') or ''}".lower() for w in words)]
    hits.sort(key=lambda p: p.get("due") or "9999")
    return {"count": len(hits), "promises": [show(p) for p in hits[:30]]}


@tool("self", "read", "Read one promise in full.", {"id": "The promise id"})
def promise_read(id):
    return show(_get(ledger.load(), id))


@tool("self", "own", "Add a promise to the owner's list, when the owner says that they, or someone else, promised something.",
      {"person": "Who it was promised to, or who promised it", "what": "What was promised, e.g. send the deck",
       "due": "YYYY-MM-DD, only if a day was said", "direction": "mine (default: the owner promised it) or to_me"},
      optional=["due", "direction"])
def promise_add(person, what, due="", direction="mine"):
    if direction not in ("mine", "to_me"):
        raise ValueError("direction must be mine or to_me")
    if due:
        due = dt.date.fromisoformat(due).isoformat()
    p = {"id": uuid.uuid4().hex[:12], "direction": direction, "person": person[:200], "what": what[:500], "quote": what[:500],
         "due": due or None, "due_words": None, "due_time": None, "source": "agent", "subject": "", "link": "",
         "message_id": None, "sent": dt.date.today().isoformat(), "status": "open"}
    with ledger.LOCK:
        items = ledger.load()
        added = ledger.add(items, [p])
        ledger.save(items)
    return {"added": True, "id": p["id"]} if added else {"added": False, "why": "it is already on the list"}


@tool("self", "own", "Move a promise's due date.", {"id": "The promise id", "to": "tomorrow, monday, or a date YYYY-MM-DD"})
def promise_snooze(id, to):
    if re.match(r"^\d{4}-\d\d-\d\d$", to):
        to = (dt.date.fromisoformat(to) - dt.date.today()).days
    with ledger.LOCK:
        items = ledger.load()
        if _get(items, id)["status"] != "open":
            raise ValueError("that promise is closed")
        p = ledger.snooze(items, id, to)
        ledger.save(items)
    return {"id": id, "due": p["due"]}


@tool("self", "own", "Mark a promise as kept, only when there is proof that it was done.",
      {"id": "The promise id", "evidence": "The proof: a link if there is one, else what shows it was done"})
def promise_kept(id, evidence):
    if not mark_kept(id, evidence, evidence):
        raise ValueError("no open promise has that id")
    return {"id": id, "status": "kept"}


def mark_kept(pid, why, link="", mine_only=False):
    """Close an open promise as kept, with its proof. Returns it, or None if it isn't open (or isn't the owner's own)."""
    link = link if re.match(r"^https?://\S+$", link or "") else ""
    with ledger.LOCK:
        items = ledger.load()
        p = next((x for x in items if x["id"] == pid and x["status"] == "open"), None)
        if not p or (mine_only and p["direction"] != "mine"):
            return None
        ledger.set_status(items, pid, "kept")
        p["kept_by"] = {"why": why[:200], "link": link}
        p["kept_link"] = link
        ledger.save(items)
    return p
