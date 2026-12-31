"""Turn the time words in a promise into a due date.

"by Friday", "tomorrow", "tonight", "end of the week", "next week", "in 3 days", "on 5 Jan", "by the 5th".
Everything is relative to when the message was sent. Returns (date, words) or (None, None).
"""
import datetime as dt
import re

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
       "couple of": 2, "few": 3}

MONTH_RE = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"


SHORT_TOMORROW = re.compile(r"\b(?:tmrw|tmrow|tmr|tomo|tomorow|tommorow|tommorrow|2moro|2morrow)\b")

CLOCK = re.compile(r"(?<![\d:.])(\d{1,2})(?:[:.](\d{2}))?\s?([ap])\.?\s?m\b\.?|(?<![\d:.])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])", re.I)
AT_HOUR = re.compile(r"\b(?:at|by|around)\s+(\d{1,2})(?:\s?o'?clock)?(?![\d:.]|\s?(?:st|nd|rd|th|days?|%|am|pm|jan|feb|mar|apr|may|"
                     r"jun|jul|aug|sep|oct|nov|dec))\b", re.I)


def parse_time(text):
    """"2 p.m." -> "14:00", "2:30pm" -> "14:30", "14:05", "at 5" -> "17:00" (nobody means 5 in the morning)."""
    m = CLOCK.search(text)
    if m and m.group(3):
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if 1 <= h <= 12 and mi < 60:
            return f"{h % 12 + (12 if m.group(3).lower() == 'p' else 0):02d}:{mi:02d}"
    if m and m.group(4):
        return f"{int(m.group(4)):02d}:{m.group(5)}"
    m = AT_HOUR.search(text)
    if m and 1 <= int(m.group(1)) <= 12:
        h = int(m.group(1))
        return f"{h + 12 if h <= 7 else h:02d}:00"
    return None


def _next_weekday(start, wd, allow_today=True):
    d = (wd - start.weekday()) % 7
    if d == 0 and not allow_today:
        d = 7
    return start + dt.timedelta(days=d)


def _month_day(sent, month, day):
    year = sent.year
    try:
        d = dt.date(year, month, day)
    except ValueError:
        return None
    if d < sent - dt.timedelta(days=14):  # "5 Jan" said in late December means next year
        d = dt.date(year + 1, month, day)
    return d


def parse_due(text, sent):
    """text: the promise sentence. sent: datetime.date the message was sent."""
    t = SHORT_TOMORROW.sub("tomorrow", text.lower())

    rules = [
        (r"\bday after (?:tomorrow|tmrw)\b", lambda m: sent + dt.timedelta(days=2)),  # before plain "tomorrow"
        (r"\b(today|tonight|this evening|this afternoon|end of (?:the )?day|eod|by close)\b", lambda m: sent),
        (r"\btomorrow\b", lambda m: sent + dt.timedelta(days=1)),
        (r"\b(?:end of (?:the |this )?week|this week|eow)\b", lambda m: _next_weekday(sent, 4)),
        (r"\bnext week\b", lambda m: _next_weekday(sent, 0, allow_today=False)),
        (r"\b(?:this|the) weekend\b", lambda m: _next_weekday(sent, 5)),
        (r"\bnext month\b", lambda m: (sent.replace(day=1) + dt.timedelta(days=32)).replace(day=1)),
        (r"\bin (a|an|one|two|three|four|five|six|seven|couple of|few|\d+) days?\b",
         lambda m: sent + dt.timedelta(days=NUM.get(m.group(1)) or int(m.group(1)))),
        (r"\bin (a|an|one|two|three|couple of|few|\d+) weeks?\b",
         lambda m: sent + dt.timedelta(weeks=NUM.get(m.group(1)) or int(m.group(1)))),
        (r"\b(\d{1,2})(?:st|nd|rd|th)? (?:of )?" + MONTH_RE + r"\b",
         lambda m: _month_day(sent, MONTHS.index(m.group(2)[:3]) + 1, int(m.group(1)))),
        (r"\b" + MONTH_RE + r" (\d{1,2})(?:st|nd|rd|th)?\b",
         lambda m: _month_day(sent, MONTHS.index(m.group(1)[:3]) + 1, int(m.group(2)))),
        (r"\b(?:next )?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
         lambda m: _next_weekday(sent, DAYS.index(m.group(1)), allow_today=False)),  # said on a Sunday, "Sunday" means next one
        (r"\b(?:by|on) the (\d{1,2})(?:st|nd|rd|th)\b", lambda m: _by_the(sent, int(m.group(1)))),
    ]
    for pat, fn in rules:
        m = re.search(pat, t)
        if m:
            d = fn(m)
            if d:
                return d, m.group(0)
    m = re.search(r"\b(soon|shortly|asap|in a bit|later|(?:next|this|the next) sprint|"
                  r"after the (?:holidays|break|new year)|next release|eventually)\b", t)
    if m:  # a vague time is kept as words; we never make up a date for it
        return None, m.group(0)
    return None, None


def _by_the(sent, day):
    try:
        d = sent.replace(day=day)
    except ValueError:
        return None
    if d < sent:
        d = (sent.replace(day=1) + dt.timedelta(days=32)).replace(day=day)
    return d
