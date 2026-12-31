"""Find promises in a message.

A message is a dict: id, source, from, to, date (YYYY-MM-DD...), subject, text, link, mine (True if I sent it).
A promise is a dict: id, direction ("mine" = I promised, "to_me" = someone promised me), person, what, quote,
due, due_words, source, link, message_id, sent, status.
"""
import datetime as dt
import hashlib
import re

from .dates import parse_due, parse_time

COMMIT = (r"\b(i'?ll|i will|i'?m going to|i am going to|i shall|i promise(?: to)?|we'?ll|we will|we'?re going to|"
          r"i can(?= (?:get|send|have|share|do|work|take|pick|look|fix|help|review|write|add)\b)|"
          r"let me(?= (?:get|send|check|find|share|look|fix|draft|write|put|take|review|investigate|ping|update|"
          r"test|try|dig|add|sort)\b)|"
          r"leave it with me|consider it done|i'?ll make sure|will do)\b")

# "Will fix by Friday": a comment that starts with a bare "will <verb>" is the author speaking
BARE_WILL = re.compile(r"^(?:(?:ok|okay|sure|yes|yep|thanks|thank you|good catch|on it)[,!.]?\s+)?(will) "
                       r"(?!(?:you|he|she|they|it|this|that|there|we|i|someone|anyone|be|not|never)\b)(?=[a-z])")

# Things that look like promises but are not
NOT_PROMISE = [
    r"\b(i'?ll|i will) (?:never|not)\b", r"\bwon'?t\b", r"\b(?:i'?ll|we'?ll) see\b",
    r"\b(?:talk|speak|catch up|chat) (?:to you |with you )?(?:soon|later)\b", r"\bsee you\b",
    r"\blet me know\b", r"\b(?:i'?ll|i will) (?:be|have been) (?:honest|frank|brief)\b",
    r"\bif (?:you|he|she|they) (?:want|need|like)\b.*\?$", r"\bwould\b.*\?$", r"\bi wish\b",
    r"\b(?:i'?ll|i will) (?:keep|leave) (?:it|this) (?:short|brief)\b", r"\bthanks?\b.*\bwill do\b$",
    # negations: "we will not", "I'm not going to", "we'll never"
    r"\b(?:i'?ll|i will|we'?ll|we will|i'?m|i am|we'?re|we are) (?:not|never)\b", r"\b(?:i|we) (?:can'?t|cannot)\b",
    # not a commitment: "I'll admit", "I'll pass", "I'll leave that to the maintainers"
    r"\b(?:i'?ll|i will) (?:admit|say|pass|bite)\b", r"\b(?:i'?ll|i will) leave (?:it|that|this) (?:to|for|up to)\b",
]

# Said before the promise, these make it conditional or unsure: "If I get time I'll...", "Maybe I'll..."
HEDGE = re.compile(r"\b(?:if|unless|maybe|perhaps|probably|possibly|hopefully|might|not sure|i think|i guess|"
                   r"i hope|wonder)\b")

FILLER = ("leave it with me", "consider it done", "will do", "i'll make sure")

QUOTE_START = re.compile(r"^(?:on .+ wrote:|-----original message-----|from: .+)$", re.I | re.M)


CODE_FENCE = re.compile(r"^[ \t]*(```|~~~).*?(?:^[ \t]*\1[^\n]*$|\Z)", re.S | re.M)


def clean_body(text):
    """Drop code blocks, quoted replies and signatures: only the new words count."""
    text = CODE_FENCE.sub("\n", text.replace("\u2019", "'"))
    m = QUOTE_START.search(text)
    if m:
        text = text[:m.start()]
    lines = []
    for line in text.splitlines():
        if line.strip() == "--" or line.startswith("-- "):
            break
        if line.lstrip().startswith(">"):
            continue
        lines.append(line)
    return "\n".join(lines)


def sentences(text):
    text = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", text)
    return [p.strip() for p in parts if p.strip()]


def what_of(sentence, m):
    """'Sure, I'll send you the deck by Friday.' -> 'send you the deck by Friday'"""
    rest = sentence[m.end():].strip(" ,:;-")
    rest = re.sub(r"^(?:to|definitely|also|then|just|quickly|happily|gladly)\s+", "", rest, flags=re.I)
    rest = rest.rstrip(".!")
    if not rest or m.group(1).lower() in FILLER:
        rest = sentence.rstrip(".!")
    return rest


def find_promises(msg, me=""):
    try:
        sent = dt.date.fromisoformat(str(msg.get("date", ""))[:10])
    except ValueError:
        sent = dt.date.today()
    mine = bool(msg.get("mine"))
    if not mine and _name(msg.get("from")).lower().endswith("[bot]"):
        return []  # bots announce, they don't promise
    out = []
    for s in sentences(clean_body(msg.get("text", ""))):
        low = s.lower()
        ms = list(re.finditer(COMMIT, low)) or [x for x in [BARE_WILL.match(low)] if x]
        if not ms:
            continue
        # "Leave it with me, I'll review the PR tonight": the concrete "I'll ..." says what the promise is
        m = next((x for x in ms if x.group(1) not in FILLER), ms[0])
        if any(re.search(p, low) for p in NOT_PROMISE):
            continue
        if low.endswith("?") and not re.search(r"\b(i'?ll|i will)\b", low[:m.end()]):
            continue
        if HEDGE.search(low[:m.start()]):
            continue
        due, words = parse_due(s, sent)
        what = what_of(s, m)
        if len(what.split()) < 2:
            continue
        person = msg.get("to") if mine else msg.get("from")
        pid = hashlib.sha1(f"{msg.get('source')}|{msg.get('id')}|{s}".encode()).hexdigest()[:12]
        out.append({
            "id": pid,
            "direction": "mine" if mine else "to_me",
            "person": _name(person),
            "what": what,
            "quote": s,
            "due": due.isoformat() if due else None,
            "due_words": words,
            "due_time": parse_time(s) if due else None,
            "source": msg.get("source"),
            "subject": msg.get("subject", ""),
            "link": msg.get("link", ""),
            "message_id": msg.get("id"),
            "sent": sent.isoformat(),
            "status": "open",
        })
    return out


def _name(addr):
    """'Ravi Kumar <ravi@x.com>' -> 'Ravi Kumar'; 'ravi@x.com' -> 'ravi@x.com'"""
    if isinstance(addr, list):
        addr = ", ".join(_name(a) for a in addr)
    addr = str(addr or "").strip()
    m = re.match(r'^"?([^"<]+?)"?\s*<[^>]+>$', addr)
    return m.group(1).strip() if m else addr
