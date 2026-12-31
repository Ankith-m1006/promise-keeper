"""What is on the phone screen, as messages for pk.extract.

The Android app reads the screen with ML Kit text recognition and posts text blocks with pixel boxes, or the text
the user shared to it. messages(payload) turns that into message dicts and says who said each one: "me" or the
other person, so promises are caught in both directions.

Screen capture: {"app", "app_label", "width", "height", "captured_at",
                 "blocks": [{"text", "left", "top", "right", "bottom"}]}
Shared text:    {"app", "app_label", "text", "shared_at", "me" (optional: my name in a chat export)}
"""
import datetime as dt
import hashlib
import os
import re

from .dates import DAYS, MONTHS

CHAT_APPS = {
    "com.whatsapp", "com.whatsapp.w4b", "org.telegram.messenger", "org.thoughtcrime.securesms",
    "com.google.android.apps.messaging", "com.instagram.android", "com.Slack", "com.microsoft.teams",
    "com.facebook.orca", "com.linkedin.android",
}
MAIL_APPS = {"com.google.android.gm", "com.microsoft.office.outlook"}

STATUS_BAR = 0.04   # top of the screen: clock, battery, signal
APP_BAR = 0.13      # chat name, "online", "last seen"
NAV_BAR = 0.965     # bottom of the screen: navigation
KEYBOARD = 0.65     # when the keyboard is up it takes the bottom ~35%

_TICKS = r"[\s✓✔✅√✓✔]*"
TIME = r"\d{1,2}[:.]\d{2}(?:\s?[  ]?\s?(?:am|pm|a\.m\.|p\.m\.))?"
DAY_WORDS = r"(?:today|yesterday|now|just now|monday|tuesday|wednesday|thursday|friday|saturday|sunday|" \
            r"mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)"
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
JUNK = [
    rf"^(?:edited\s+)?(?:{DAY_WORDS},?\s*)?(?:at\s+)?{TIME}{_TICKS}$",           # 2:05 pm, 14:05 ✓✓, Yesterday 9:10 pm
    rf"^{DAY_WORDS}{_TICKS}$",                                      # Today, Yesterday, Monday
    rf"^(?:{DAY_WORDS},?\s+)?\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTH},?(?:\s+\d{{4}})?$",    # 31 December 2026
    rf"^(?:{DAY_WORDS},?\s+)?{MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?(?:\s+\d{{4}})?$",    # December 31, 2026
    r"^\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}$",                           # 31/12/2026
    r"^\d+\s+unread messages?$", r"^\d+\s+(?:min|mins|minutes?|h|hr|hours?)\s+ago$",
    r"^(?:message|type a message|write a message|send a message|text message|rcs message|sms message|"
    r"message [#@]\S.{0,30}|chat|aa|reply|reply all|forward|edited|forwarded|seen|delivered|read|sent|sending)"
    r"\s*(?:\.\.\.|\u2026)?$",
    r"^[^\w]*$",                                                    # icons and ticks only
]
JUNK = [re.compile(p, re.I) for p in JUNK]
TRAILING_TIME = re.compile(rf"\s+(?:edited\s+)?{TIME}{_TICKS}$", re.I)

SYSTEM = re.compile(
    r"^(?:messages and calls are end-to-end encrypted|messages are end-to-end encrypted|"
    r"you deleted this message|this message was deleted|missed (?:voice|video) call|"
    r"(?:voice|video) call\b|tap to learn more|.{0,40} (?:joined|left|was added|added .{1,40}|"
    r"changed (?:the )?(?:group|subject|this group's icon).*)$|you created group|<media omitted>|"
    r"image omitted|sticker omitted|this chat is with a business account|disappearing messages)",
    re.I)

HEADER_NOISE = re.compile(
    r"^(?:online|offline|typing\s*\.*|.{1,30} is typing\s*\.*|recording audio\s*\.*|last seen.*|"
    r"tap here for (?:contact|group) info|tap here for more info|click here for contact info|"
    r"active (?:now|today|\d+\s*\w+ ago)|active|\d+ (?:members|participants|subscribers)|"
    r"business account|bot|connecting\s*\.*|waiting for network\s*\.*|updating\s*\.*)$", re.I)

NAME_LINE = re.compile(r"^~?\s?(?:[A-Zऀ-෿][\w.'ऀ-෿-]*)(?:\s+[A-Za-zऀ-෿][\w.'-]*){0,2}"
                       r"(?:\s+\+?\d[\d\s-]{7,})?$")
PHONE = re.compile(r"^\+?\d[\d\s()-]{7,}$")
KEY_STRIPS = {"qwertyuiop", "asdfghjkl", "zxcvbnm", "1234567890", "azertyuiop", "qwertzuiop", "yxcvbnm"}
KEY_ROW = re.compile(r"^(?:[a-z0-9,.?!'@#]\s*){1,}$", re.I)


def messages(payload):
    """payload: a screen capture or shared text (see the module doc). Returns message dicts for pk.extract."""
    payload = payload or {}
    if payload.get("blocks") is not None:
        return _from_screen(payload)
    return _from_share(payload)


# ---------- the screen ----------

def _from_screen(p):
    app, label = str(p.get("app") or ""), str(p.get("app_label") or p.get("app") or "Phone")
    lines = _lines(p.get("blocks") or [])
    w = float(p.get("width") or max([ln["r"] for ln in lines] + [1]))
    h = float(p.get("height") or max([ln["b"] for ln in lines] + [1]))
    date = _date(p.get("captured_at"))
    lines = [ln for ln in lines if STATUS_BAR * h <= ln["cy"] <= NAV_BAR * h]
    lines = _cut_keyboard(lines, h)
    # a shared screenshot has no app name; the phone says when it saw bubbles on both sides
    unnamed = app in ("", "unknown", "screenshot")
    if app in CHAT_APPS or (unnamed and p.get("looks_like_chat") is True):
        return _chat(lines, app, label, w, h, date)
    if app in MAIL_APPS:
        return _mail(lines, app, label, w, h, date)
    return _notes(lines, app, label, w, h, date)


def _lines(blocks):
    """ML Kit blocks -> one entry per text line. A paragraph block is split into lines sharing its box."""
    out = []
    for b in blocks:
        text = str(b.get("text") or "").replace("’", "'")
        parts = [t.strip() for t in text.split("\n") if t.strip()]
        if not parts:
            continue
        try:
            left, top, right, bottom = (float(b.get(k) or 0) for k in ("left", "top", "right", "bottom"))
        except (TypeError, ValueError):
            continue
        step = max(bottom - top, 1.0) / len(parts)
        for i, t in enumerate(parts):
            out.append(_line(t, left, top + i * step, right, top + (i + 1) * step))
    out.sort(key=lambda ln: (ln["t"], ln["l"]))
    return out


def _line(text, left, top, right, bottom):
    return {"text": re.sub(r"\s+", " ", text), "l": left, "t": top, "r": right, "b": bottom,
            "cx": (left + right) / 2, "cy": (top + bottom) / 2, "h": max(bottom - top, 1.0)}


def _cut_keyboard(lines, h):
    """Rows of single letters low on the screen are the keyboard: drop it and everything under its top."""
    keys = [ln for ln in lines if ln["cy"] > 0.5 * h and (KEY_ROW.match(ln["text"]) and all(
        len(tok) == 1 for tok in ln["text"].split()) or ln["text"].replace(" ", "").lower() in KEY_STRIPS)]
    if len(keys) < 3:
        return lines
    top = min(min(ln["t"] for ln in keys), KEYBOARD * h)
    # the word suggestions and the input box sit just above the keys
    return [ln for ln in lines if ln["b"] <= top]


def _junk(text):
    t = text.strip()
    return any(p.match(t) for p in JUNK)


def _strip_time(text):
    return TRAILING_TIME.sub("", text).strip()


def _same_row(lines):
    """Merge pieces of one row (a name and a phone number, words split by ML Kit) into one line."""
    out = []
    for ln in sorted(lines, key=lambda x: (x["t"], x["l"])):
        prev = out[-1] if out else None
        if prev and abs(prev["cy"] - ln["cy"]) < 0.4 * min(prev["h"], ln["h"]) and ln["l"] >= prev["r"] - 2 \
                and ln["l"] - prev["r"] < 4 * prev["h"]:
            merged = _line(prev["text"] + " " + ln["text"], prev["l"], min(prev["t"], ln["t"]), ln["r"],
                           max(prev["b"], ln["b"]))
            merged["broken"] = prev.get("broken")
            out[-1] = merged
        else:
            out.append(dict(ln))
    return out


def _chat(lines, app, label, w, h, date):
    bar = [ln for ln in lines if ln["cy"] < APP_BAR * h]
    body = [ln for ln in lines if ln["cy"] >= APP_BAR * h]
    name, group = _chat_name(bar)

    # keep the words, remember where the timestamps and separators were: they end a bubble
    kept, breaks, days = [], [], []
    for ln in body:
        if _junk(ln["text"]):
            breaks.append(ln["cy"])
            day = _separator_day(ln["text"], date) if 0.35 * w < ln["cx"] < 0.65 * w else None
            if day:
                days.append((ln["cy"], day))
            continue
        text = _strip_time(ln["text"])
        if not text or _junk(text):
            breaks.append(ln["cy"])
            continue
        if text != ln["text"]:
            ln = dict(ln, text=text, ends=True)
        kept.append(ln)
    kept = _same_row(kept)

    for ln in kept:
        if ln["cx"] > 0.55 * w:
            ln["side"] = "mine"
        elif ln["cx"] < 0.45 * w:
            ln["side"] = "theirs"
        else:
            ln["side"] = "mine" if ln["r"] > 0.9 * w else "theirs"

    bubbles = []
    for ln in kept:
        cur = bubbles[-1] if bubbles else None
        if cur and _joins(cur["lines"][-1], ln, w, breaks):
            cur["lines"].append(ln)
        else:
            bubbles.append({"side": ln["side"], "lines": [ln]})

    out, sender = [], None
    group = group or any(_sender_line(b["lines"][0]["text"]) and b["lines"][0]["text"].lstrip().startswith("~")
                         for b in bubbles if b["side"] == "theirs")
    for b in bubbles:
        texts = [ln["text"] for ln in b["lines"]]
        if b["side"] == "mine":
            sender = None
        elif group and len(texts) > 1 and _sender_line(texts[0]):
            sender = _sender_name(texts[0])
            texts = texts[1:]
        text = " ".join(texts).strip()
        if not text or SYSTEM.match(text):
            continue
        mine = b["side"] == "mine"
        who = sender if (group and sender) else name
        out.append(_msg(app, label, "screen", _day_at(b["lines"][0]["cy"], days, date), text, mine,
                        frm="me" if mine else (who or label), to=(name or label) if mine else "me",
                        subject=f"{label} · {name}" if name else label))
    return out


def _separator_day(text, date):
    """The day a chat separator names: "Yesterday", "Monday", "31 December 2026". None if it isn't a day."""
    today = dt.date.fromisoformat(date)
    t = text.strip().lower().rstrip(".")
    if t == "today":
        return today
    if t == "yesterday":
        return today - dt.timedelta(days=1)
    if t in DAYS:
        return today - dt.timedelta(days=(today.weekday() - DAYS.index(t)) % 7 or 7)
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3})[a-z]*\.?,?(?:\s+(\d{4}))?$", t)
    d, mon, y = (m.group(1), m.group(2), m.group(3)) if m else (None, None, None)
    if not m:
        m = re.search(r"([a-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?(?:\s+(\d{4}))?$", t)
        if m:
            mon, d, y = m.groups()
    if not m or mon not in MONTHS:
        return None
    try:
        day = dt.date(int(y or today.year), MONTHS.index(mon) + 1, int(d))
    except ValueError:
        return None
    return day.replace(year=day.year - 1) if not y and day > today else day


def _day_at(y, days, date):
    """The day of a bubble: the nearest separator above it. Above the first separator it is an earlier day."""
    if not days:
        return date
    days = sorted(days)
    above = [d for cy, d in days if cy <= y]
    return (above[-1] if above else days[0][1] - dt.timedelta(days=1)).isoformat()


def _joins(prev, ln, w, breaks):
    if prev["side"] != ln["side"] or prev.get("ends"):
        return False
    if any(prev["cy"] < y < ln["cy"] for y in breaks):
        return False
    if ln["t"] - prev["t"] >= 1.6 * prev["h"]:
        return False
    return abs(ln["l"] - prev["l"]) < 0.06 * w or abs(ln["r"] - prev["r"]) < 0.06 * w


def _chat_name(bar):
    """Top-most meaningful words in the app bar; a member list under it means a group."""
    words = []
    for ln in sorted(bar, key=lambda x: (x["t"], x["l"])):
        t = ln["text"].strip()
        if _junk(t) or HEADER_NOISE.match(t) or re.fullmatch(r"[\d\s+().-]+", t) or len(t) < 2 \
                or t.lower() in ("back", "call", "video call", "more options", "search"):
            continue
        words.append(t)
    if not words:
        return "", False
    name = words[0]
    group = any(re.search(r",|\byou\b|members|participants", t, re.I) for t in words[1:])
    return name, group


def _sender_line(text):
    t = text.strip()
    if len(t) > 40 or re.search(r"[.!?]$", t):
        return False
    return bool(PHONE.match(t) or (t.startswith("~") and len(t) > 2) or NAME_LINE.match(t))


def _sender_name(text):
    t = text.strip().lstrip("~").strip()
    if PHONE.match(t):
        return t
    name = re.sub(r"\s+\+?\d[\d\s()-]{7,}$", "", t).strip()
    return name or t


# ---------- email ----------

TO_LINE = re.compile(r"^to:?\s+(.+?)[\s▾⌄˅∨v>]*$", re.I)
MAIL_NOISE = re.compile(r"^(?:inbox|primary|social|promotions|updates|important|starred|sent|drafts|outbox|"
                        r"reply|reply all|forward|react|translate|show quoted text|view entire message|"
                        r"[a-z]|details|hide|unsubscribe|external|summarise this email|summarize this email)$", re.I)


def _mail(lines, app, label, w, h, date):
    lines = [ln for ln in lines if not MAIL_NOISE.match(ln["text"].strip())]
    to_i = next((i for i, ln in enumerate(lines) if TO_LINE.match(ln["text"]) and ln["cy"] < 0.6 * h), None)
    if to_i is None:  # not an open email (an inbox list, a compose box): read it as plain paragraphs
        return _notes(lines, app, label, w, h, date)
    to_ln = lines[to_i]
    to_who = TO_LINE.match(to_ln["text"]).group(1).strip()
    to_who = re.sub(r"\s*(?:and|\+)\s*\d+\s*(?:others?|more)?$", "", to_who).strip()

    above = [ln for ln in lines[:to_i] if ln["b"] <= to_ln["t"] + 2]
    sender_ln = None
    for ln in sorted(above, key=lambda x: -x["b"]):
        t = _strip_time(ln["text"])
        if t and not _junk(t):
            sender_ln = dict(ln, text=t)
            break
    sender = re.sub(r"\s*<[^>]+>\s*$", "", sender_ln["text"]).strip() if sender_ln else ""
    sender = re.sub(r"\s+\S+@\S+$", "", sender).strip()

    top = [ln for ln in above if sender_ln is None or ln["b"] <= sender_ln["t"] + 2]
    top = [ln for ln in top if not _junk(ln["text"])]
    subject = ""
    if top:
        tallest = max(ln["h"] for ln in top)
        subject = " ".join(ln["text"] for ln in top if ln["h"] >= 0.9 * tallest).strip()

    body_lines = [ln for ln in lines[to_i + 1:] if not _junk(ln["text"])]
    text = "\n".join(" ".join(ln["text"] for ln in para) for para in _paragraphs(body_lines, w)).strip()
    if not text:
        return []
    mine = sender.lower() in ("me", "you") or to_who.lower() not in ("me", "you") and not sender
    if mine:
        frm, to = "me", to_who
    else:
        frm, to = sender or label, "me"
    return [_msg(app, label, "screen", date, text, mine, frm=frm, to=to, subject=subject or label)]


# ---------- anything else: a note or a doc I wrote ----------

def _paragraphs(lines, w):
    paras = []
    for ln in sorted(lines, key=lambda x: (x["t"], x["l"])):
        prev = paras[-1][-1] if paras else None
        if prev and ln["t"] - prev["t"] < 1.6 * prev["h"] and abs(ln["l"] - prev["l"]) < 0.06 * w:
            paras[-1].append(ln)
        else:
            paras.append([ln])
    return paras


def _notes(lines, app, label, w, h, date):
    lines = [ln for ln in lines if not _junk(ln["text"])]
    out = []
    for para in _paragraphs(lines, w):
        text = " ".join(ln["text"] for ln in para).strip()
        if text:
            out.append(_msg(app, label, "screen", date, text, True, frm="me", to=label, subject=label))
    return out


# ---------- shared text ----------

# [31/12/26, 2:05 pm] Ravi: ...   (iOS export, copied messages)
IOS_LINE = re.compile(r"^‎?\[(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4}),?\s+(\d{1,2}[:.]\d{2}(?:[:.]\d{2})?)"
                      r"(?:\s*[  ]?\s*([ap]\.?m\.?))?\]\s*([^:]{1,60}?):\s?(.*)$", re.I)
# 31/12/2026, 14:05 - Ravi: ...   (Android export)
ANDROID_LINE = re.compile(r"^‎?(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4}),?\s+(\d{1,2}[:.]\d{2})"
                          r"(?:\s*[  ]?\s*([ap]\.?m\.?))?\s+[-–]\s+([^:]{1,60}?):\s?(.*)$", re.I)
ANDROID_SYSTEM = re.compile(r"^‎?\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4},?\s+\d{1,2}[:.]\d{2}"
                            r"(?:\s*[  ]?\s*[ap]\.?m\.?)?\s+[-–]\s+[^:]*$", re.I)
SPEAKER = re.compile(r"^([A-Z~][\w .'~+-]{0,40}):\s+(\S.*)$", re.S)
ME_NAMES = {"you", "me", "myself"}


def _from_share(p):
    app, label = str(p.get("app") or ""), str(p.get("app_label") or p.get("app") or "Shared")
    text = str(p.get("text") or "").replace("’", "'").replace("\r\n", "\n").strip()
    date = _date(p.get("shared_at"))
    if not text:
        return []
    chat = _export(text)
    if chat:
        return _export_messages(chat, app, label, date, p.get("me") or os.environ.get("PK_ME", ""))
    m = SPEAKER.match(text)
    if m and len(m.group(1).split()) <= 3 and m.group(1).strip().lower() not in ME_NAMES:
        who = m.group(1).strip().lstrip("~").strip()
        return [_msg(app, label, "share", date, m.group(2).strip(), False, frm=who, to="me",
                     subject=f"{label} · {who}")]
    body = m.group(2).strip() if m else text
    return [_msg(app, label, "share", date, body, True, frm="me", to=label, subject=label)]


def _export(text):
    """Chat export lines -> [(date, speaker, text)], or None when the text is not an export."""
    rows, hits = [], 0
    for line in text.split("\n"):
        m = IOS_LINE.match(line.strip()) or ANDROID_LINE.match(line.strip())
        if m:
            hits += 1
            rows.append([(m.group(1), m.group(2), m.group(3)), m.group(6).strip().lstrip("~").strip(),
                         m.group(7).strip()])
        elif ANDROID_SYSTEM.match(line.strip()):
            hits += 1
            rows.append(None)  # "31/12/2026, 14:05 - Ravi joined": ends the message before it
        elif rows and rows[-1] is not None and line.strip():
            rows[-1][2] += "\n" + line.strip()
    if not hits:
        return None
    rows = [r for r in rows if r]
    dates = [r[0] for r in rows]
    dmy = not any(int(b) > 12 for _, b, _ in dates) or any(int(a) > 12 for a, _, _ in dates)
    out = []
    for (a, b, y), who, said in rows:
        day, month = (int(a), int(b)) if dmy else (int(b), int(a))
        year = int(y) + 2000 if len(y) == 2 else int(y)
        try:
            d = dt.date(year, month, day).isoformat()
        except ValueError:
            d = ""
        out.append((d, who, said.replace("‎", "").strip()))
    return out


def _export_messages(chat, app, label, date, me):
    me = str(me or "").strip().lower()
    speakers = []
    for _, who, _ in chat:
        if who not in speakers:
            speakers.append(who)

    def is_me(who):
        return who.lower() in ME_NAMES or bool(me and who.lower() == me)

    others = [s for s in speakers if not is_me(s)]
    name = others[0] if len(others) == 1 else ", ".join(others)
    out = []
    for d, who, said in chat:
        if not said or SYSTEM.match(said):
            continue
        mine = is_me(who)
        out.append(_msg(app, label, "share", d or date, said, mine, frm="me" if mine else who,
                        to=(name or label) if mine else "me", subject=f"{label} · {name}" if name else label))
    return out


# ---------- shared bits ----------

def _date(stamp):
    """'2026-12-31T14:05:00+05:30' -> '2026-12-31', the day in its own offset."""
    s = str(stamp or "").strip()
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        pass
    try:
        return dt.date.fromisoformat(s[:10]).isoformat()
    except ValueError:
        return dt.date.today().isoformat()


def _msg(app, label, source, date, text, mine, frm, to, subject):
    side = "mine" if mine else "theirs"
    return {
        "id": hashlib.sha1(f"{app}|{side}|{text}".encode("utf-8")).hexdigest()[:16],
        "source": source,
        "from": frm,
        "to": to,
        "date": date,
        "subject": subject,
        "text": text,
        "link": "",
        "mine": mine,
        "app_label": label,
    }
