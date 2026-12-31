"""Promises made by saying yes.

"We have a meeting tomorrow at 2 pm, will you join?" / "Yes" is a promise, though neither message is one alone.
This reads a chat in order: someone asks or proposes something, and the very next reply from the other side agrees.

find(msgs, today) returns [(the reply message, promise)]. Promises have the same shape as pk.extract's.
"""
import datetime as dt
import hashlib
import re

from .dates import parse_due, parse_time

POLITE = r"(?:(?:please|pls|plz|kindly|also|just|be able to)\s+)*"
YOU = r"(?:you|u|ya)"
ASK = re.compile(rf"\b(?:can|could|will|would|cn|cud|wil) {YOU} {POLITE}(.+)", re.I)
PLEASE = re.compile(r"\b(?:please|pls|plz|kindly) (.+)", re.I)
LETS = re.compile(r"\b(?:let'?s|shall we|should we|can we|how about|(?<!i )wanna|(?:do )?(?:you|u) want to) (.+)", re.I)
JOINQ = re.compile(rf"\b(?:(?:do|are|r|will|would|can) )?{YOU} (?:also )?(join|joining|come|coming|attend|attending|in|there)\b", re.I)
EVENT = re.compile(r"\b(meeting|meet ?up|meet|call|lunch|dinner|breakfast|coffee|party|class|interview|match|movie|exam|"
                   r"session|appointment|function|wedding|trip|demo|stand-?up|event|workshop|rehearsal|practice|review)\b", re.I)

# "Can you hear me?" / "Yes" promises nothing
NOT_AN_ACTION = re.compile(r"^(?:hear|see|believe|imagine|remember|understand|guess|know|feel|tell|say|talk|speak|"
                           r"explain|access|open|find|recall|read)\b", re.I)
PAST = re.compile(r"\b(?:yesterday|last (?:week|night|month)|ago|did (?:you|u)|have (?:you|u)|were (?:you|u)|was)\b", re.I)

YES = re.compile(r"^(?:(?:yes|yess+|yeah|yea|yep|yup|ya|yaa+|yah|sure|surely|ok|okay|okey|okie|oki|k|kk|done|definitely|"
                 r"absolutely|certainly|of course|ofc|for sure|no problem|np|sounds good|great|perfect|cool|fine|alright|"
                 r"i'?m in|count me in|will do|deal|agreed|works for me|"
                 r"haan|han|haa+|ha ji|haan ji|theek hai|thik hai|thik h|pakka|zaroor|bilkul|"
                 r"howdu|houdu|sari|aytu|aythu)\b|[\U0001F44D\U0001F44C✅\U0001F64C])", re.I)
UNSURE = re.compile(r"\b(?:no|nope|not|can'?t|cannot|won'?t|don'?t|sorry|busy|maybe|perhaps|might|if|unless|try|but|"
                    r"let me check|will check|will see|let'?s see|later|nahi|nahin|illa|beda)\b|\?", re.I)


def _turns(msgs):
    """Consecutive messages from one speaker are one turn: people split a thought over several bubbles."""
    turns = []
    for m in msgs:
        if turns and turns[-1][-1].get("mine") == m.get("mine") and turns[-1][-1].get("from") == m.get("from"):
            turns[-1].append(m)
        else:
            turns.append([m])
    return turns


def _sentences(text):
    # "2 p.m. we have" must not be cut at the dots of p.m.
    text = re.sub(r"\b([ap])\.\s?m\.?", r"\1m", re.sub(r"\s+", " ", text), flags=re.I)
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", text) if s.strip()]


def _request(turn):
    """What this turn asks or proposes: (what, due, due_words, due_time), or None."""
    texts = [m.get("text", "") for m in turn[-4:]]
    said = [s for t in texts for s in _sentences(t.replace("’", "'"))]
    whole = " . ".join(said)
    if PAST.search(whole):
        return None
    sent = _date(turn[-1])
    due, words = parse_due(whole, sent)
    time = parse_time(whole)
    if time and not due and not words:
        due, words = sent, None  # "call at 5?" means today
    event = EVENT.search(whole)
    dated = bool(due or time)

    what = None
    for s in reversed(said):
        m = LETS.search(s) or ASK.search(s)
        if m:
            rest = _tidy(m.group(1))
            if NOT_AN_ACTION.match(rest) and not dated:
                return None
            if re.fullmatch(r"(?:join|come|attend|be there|make it)(?: us| me| too| also)?", rest, re.I) and event:
                rest = _go(rest, event.group(1))
            what = rest
            break
        m = JOINQ.search(s)
        if m and (event or dated):
            what = _go(m.group(1), event.group(1)) if event else "join"
            break
        m = PLEASE.search(s)
        if m and not NOT_AN_ACTION.match(m.group(1)) and not re.match(r"(?:don'?t|do not|note|ignore)\b", m.group(1), re.I):
            what = _tidy(m.group(1))
            break
    if not what and event and dated and event.group(1).lower() not in ("exam", "interview", "match", "review"):  # "Meeting tomorrow 2 pm" / "Ok"
        what = _go("join", event.group(1))
    if not what or len(what) < 3:
        return None
    return what[:140], due, words, time


def _go(verb, event):
    event = re.sub(r"\s+", " ", event.lower())
    if event == "meet":
        event = "meeting"
    if re.match(r"attend", verb, re.I):
        return f"attend the {event}"
    if re.match(r"com", verb, re.I):
        return f"come to the {event}"
    return f"join the {event}"


def _tidy(t):
    return re.sub(r"\s+", " ", t).strip(" .!?,;:-")


def _yes(turn):
    first = _tidy(turn[0].get("text", "").replace("’", "'"))
    raw = " ".join(m.get("text", "") for m in turn[:2]).replace("’", "'")
    return bool(YES.match(first)) and len(first.split()) <= 12 and not UNSURE.search(raw)


def _date(msg):
    try:
        return dt.date.fromisoformat(str(msg.get("date", ""))[:10])
    except ValueError:
        return dt.date.today()


def find(msgs, today=None):
    out = []
    turns = _turns(msgs)
    for asked, reply in zip(turns, turns[1:]):
        if bool(asked[-1].get("mine")) == bool(reply[0].get("mine")) or not _yes(reply):
            continue
        req = _request(asked)
        if not req:
            continue
        what, due, words, time = req
        if due and today and due < today:
            continue  # scrolled up to an old chat: that day is gone
        r, mine = reply[0], bool(reply[0].get("mine"))
        person = asked[-1].get("from") if mine else r.get("from")
        if mine:  # they said "send me your notes": seen from my side that is "send them my notes"
            what = re.sub(r"\byour\b", "MY", what, flags=re.I)
            what = re.sub(r"\bmy\b", "their", what).replace("MY", "my")
            what = re.sub(r"\bme\b", "them", what, flags=re.I)
        ask = " ".join(m.get("text", "") for m in asked[-4:])
        quote = f'{"They" if mine else "You"}: "{_clip(ask, 160)}" {"You" if mine else "They"}: "{_clip(r.get("text", ""), 60)}"'
        key = f"agree|{person}|{what.lower()}|{due}|{time}"
        out.append((r, {
            "id": hashlib.sha1(key.encode()).hexdigest()[:12],
            "direction": "mine" if mine else "to_me",
            "person": person or "",
            "what": what,
            "quote": quote,
            "due": due.isoformat() if due else None,
            "due_words": words,
            "due_time": time,
            "source": r.get("source"),
            "subject": r.get("subject", ""),
            "link": r.get("link", ""),
            "message_id": r.get("id"),
            "sent": _date(r).isoformat(),
            "status": "open",
        }))
    return out


def merge(own, agreed):
    """The reply was itself a promise ("Yes, I'll join"): keep one, with what and when from the question."""
    p = own[0]
    if not p.get("due") and not p.get("due_words"):
        p["due"], p["due_words"], p["due_time"] = agreed["due"], agreed["due_words"], agreed["due_time"]
    elif not p.get("due_time") and p.get("due") == agreed["due"]:
        p["due_time"] = agreed["due_time"]
    if len(p["what"].split()) <= 3 or re.search(r"\b(?:it|that|there|this)\b", p["what"], re.I):
        p["what"], p["quote"] = agreed["what"], agreed["quote"]
    return own


def _clip(t, n):
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"
