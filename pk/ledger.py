"""The promise ledger: one JSON file, mirrored to Box."""
import datetime as dt
import fcntl
import json
import os
import re
import threading

HOME = os.environ.get("PK_HOME", os.path.expanduser("~/.promise-keeper"))
STOP = {"what", "did", "i", "promise", "promised", "to", "the", "a", "an", "do", "does", "owe", "owes", "me", "my",
        "say", "said", "would", "will", "is", "are", "was", "for", "of", "and", "who", "has", "have", "you", "about",
        "anything", "any", "there", "open", "promises", "tell", "show", "list"}


def path(name, home=None):
    """A file in home: the owner's PK_HOME by default, or a phone user's own folder (pk.users.Store passes it)."""
    home = home or HOME
    os.makedirs(home, exist_ok=True)
    return os.path.join(home, name)


class Lock:
    """One load-change-save at a time, between threads and between processes (the page, the morning run, the CLI)."""

    def __init__(self, name):
        self.name, self.thread, self.f = name, threading.Lock(), None

    def __enter__(self):
        self.thread.acquire()
        try:
            self.f = open(path(self.name), "a")
            fcntl.flock(self.f, fcntl.LOCK_EX)
        except BaseException:
            self.thread.release()
            raise
        return self

    def __exit__(self, *a):
        self.f.close()  # closing gives the file lock back
        self.thread.release()


LOCK = Lock("ledger.lock")


def write_private(file, text):
    """Atomic and owner-only (0600): a reader sees the old file or the new one, never half of one."""
    tmp = file + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, file)


def load(home=None):
    try:  # reading never creates the folder
        with open(os.path.join(home or HOME, "promises.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def save(items, home=None):
    tmp = path("promises.json.tmp", home)
    with open(tmp, "w") as f:
        json.dump(items, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path("promises.json", home))


def add(items, new):
    """Add new promises; skip ones already there (same id, or same person and same words)."""
    have = {p["id"] for p in items}
    key = {(p["person"].lower(), p["what"].lower()) for p in items}
    again = _done_with_dates(items)
    same = {(p["direction"], p["what"].lower(), p.get("quote", "").lower()): p for p in items if p["status"] == "open"}
    added = []
    for p in new:
        k = (p["person"].lower(), p["what"].lower())
        if p["id"] in have or (k in key and not _new_round(p, again.get(k))):
            continue
        twin = same.get((p["direction"], p["what"].lower(), p.get("quote", "").lower()))
        if twin and p["direction"] == "mine":
            # the same words said to many people is one promise, made to all of them
            twin.setdefault("also", [])
            if p["person"] not in twin["also"] and p["person"] != twin["person"]:
                twin["also"].append(p["person"])
            have.add(p["id"])
            key.add(k)
            continue
        items.append(p)
        have.add(p["id"])
        key.add(k)
        same[(p["direction"], p["what"].lower(), p.get("quote", "").lower())] = p
        added.append(p)
    return added


def _done_with_dates(items):
    """(person, what) -> the due dates it had, for promises that are all closed. "Join the meeting" can come up again."""
    dates, still_open = {}, set()
    for p in items:
        k = (p["person"].lower(), p["what"].lower())
        dates.setdefault(k, []).append(p.get("due"))
        if p["status"] == "open":
            still_open.add(k)
    return {k: v for k, v in dates.items() if k not in still_open}


def _new_round(p, old):
    """The same words as a closed promise, but for a clearly different day: a new promise, not a repeat."""
    if not old or not p.get("due") or not all(old):
        return False
    day = dt.date.fromisoformat(p["due"])
    return all(abs((day - dt.date.fromisoformat(d)).days) > 2 for d in old)


def set_status(items, pid, status):
    for p in items:
        if p["id"] == pid:
            p["status"] = status
            p["closed"] = dt.date.today().isoformat() if status != "open" else None
            return p
    return None


def due_on(items, day):
    return [p for p in items if p["status"] == "open" and p.get("due") == day.isoformat()]


def late(items, day):
    return [p for p in items if p["status"] == "open" and p.get("due") and p["due"] < day.isoformat()]


def ask(items, question):
    """'What did I promise Ravi?' / 'What does Ravi owe me?' / 'anything about the deck?'"""
    q = question.lower()
    words = [w for w in re.findall(r"[a-z0-9@.']+", q) if w not in STOP and len(w) > 1]
    direction = "to_me" if re.search(r"\b(owe|owes|promised me|did .+ promise me|waiting on|waiting for)\b", q) else (
        "mine" if re.search(r"\bdid i\b|\bi promised\b|\bi owe\b", q) else None)
    hits = []
    for p in items:
        if direction and p["direction"] != direction:
            continue
        hay = f"{p['person']} {p['what']} {p.get('subject', '')}".lower()
        score = sum(1 for w in words if w in hay)
        if score or not words:
            hits.append((score, p))
    hits.sort(key=lambda sp: (-sp[0], sp[1]["status"] != "open", sp[1].get("due") or "9999"))
    return [p for _, p in hits]


KEPT = r"\b(here is|here's|here are|attached|as promised|i'?ve sent|i have sent|just sent|please find|done:|it's done|fixed in)\b"


def _words(t):
    return {w for w in re.findall(r"[a-z]{4,}", t.lower())} - STOP - {"send", "share", "with", "your", "this", "that",
                                                                     "will", "from", "have", "back", "friday", "monday"}


def close_kept(items, msg):
    """A later message of mine to the same person that delivers the thing closes the promise as kept."""
    if not msg.get("mine") or not re.search(KEPT, msg.get("text", "").lower()):
        return []
    from .extract import _name
    to = _name(msg.get("to")).lower()
    # only the message's own words count: the thread title is shared by every promise in that thread
    body = _words(msg.get("text", ""))
    closed = []
    for p in items:
        want = _words(p["what"])
        if p["status"] == "open" and p["direction"] == "mine" and p["person"].lower() == to \
                and p["sent"] <= str(msg.get("date", ""))[:10] and len(want & body) >= min(2, len(want)):
            p["status"], p["closed"], p["kept_link"] = "kept", str(msg.get("date", ""))[:10], msg.get("link", "")
            closed.append(p)
    return closed


def who(p):
    """The person, or "Ravi and 28 others" when the same promise went to many people."""
    n = len(p.get("also") or [])
    return p["person"] + (f" and {n} other{'s' if n != 1 else ''}" if n else "")


def snooze_date(days_or_keyword, today=None):
    """'tomorrow' -> the day after today; 'monday' -> the next Monday (a week on if today is Monday); 3 -> today + 3."""
    today = today or dt.date.today()
    k = str(days_or_keyword).strip().lower()
    if k == "tomorrow":
        return today + dt.timedelta(days=1)
    if k in ("monday", "mon", "next monday"):
        return today + dt.timedelta(days=7 - today.weekday())
    try:
        n = int(k)
    except ValueError:
        raise ValueError(f"snooze to 'tomorrow', 'monday' or a number of days, not {days_or_keyword!r}")
    if n < 1:
        raise ValueError("snooze by at least one day")
    return today + dt.timedelta(days=n)


def snooze(items, pid, days_or_keyword, today=None):
    """Move a promise's due date. The old date is kept in snoozed_from, the first time words in first_due_words."""
    new = snooze_date(days_or_keyword, today)
    for p in items:
        if p["id"] == pid:
            if "first_due_words" not in p:
                p["first_due_words"] = p.get("due_words")
            p["snoozed_from"] = p.get("due")
            p["due"] = new.isoformat()
            p["due_words"] = f"snoozed to {new:%a} {new.day} {new:%b}"
            return p
    return None
