"""The promise score and the weekly recap. Honest numbers: only promises that came due or were closed are scored."""
import datetime as dt

from . import remind

KEPT = ("kept", "done")


def _tally(ps, today):
    t = {"total": len(ps), "kept": 0, "open": 0, "late": 0, "dropped": 0, "on_time": 0, "kept_late": 0}
    day = today.isoformat()
    for p in ps:  # a grouped promise (p["also"]) is one entry, so it counts once
        due, closed = p.get("due"), p.get("closed")
        if p["status"] in KEPT:
            t["kept"] += 1
            if due and closed:  # no date given: kept, but never on time or late
                t["on_time" if closed <= due else "kept_late"] += 1
        elif p["status"] == "dropped":
            t["dropped"] += 1
        elif due and due < day:
            t["late"] += 1
        else:
            t["open"] += 1  # open and not yet due (or no date)
    t["scored"] = t["kept"] + t["dropped"] + t["late"]  # open-and-not-due-yet is not a miss yet
    return t


def _plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _sentence(t, kept_by, made_to=""):
    """'You kept 7 of 9 promises (5 on time), 2 not due yet' / 'Others kept 1 of 2 promises made to you'."""
    if not t["total"]:
        return ""
    if not t["scored"]:
        return f"{_plural(t['open'], 'promise')} {made_to or 'made by you'}, none due yet"
    s = f"{kept_by} kept {t['kept']} of {_plural(t['scored'], 'promise')}" + (f" {made_to}" if made_to else "")
    if t["on_time"] or t["kept_late"]:
        s += f" ({t['on_time']} on time)"
    if t["open"]:
        s += f", {t['open']} not due yet"
    return s


def score(items, today=None):
    """{"mine": counts, "theirs": counts, "line": "You kept 7 of 9 promises (5 on time). Others kept ..."}"""
    today = today or dt.date.today()
    mine = _tally([p for p in items if p.get("direction") == "mine"], today)
    theirs = _tally([p for p in items if p.get("direction") == "to_me"], today)
    parts = [s for s in (_sentence(mine, "You"), _sentence(theirs, "Others", "made to you")) if s]
    line = ". ".join(parts) + "." if parts else "No promises yet."
    return {"mine": mine, "theirs": theirs, "line": line}


def recap(items, today=None):
    """The last 7 days: made, kept, still late, coming up in the next 7 days, and the score line."""
    today = today or dt.date.today()
    start, day, ahead = (today - dt.timedelta(days=6)).isoformat(), today.isoformat(), \
        (today + dt.timedelta(days=7)).isoformat()
    made = [p for p in items if start <= str(p.get("sent") or "")[:10] <= day]
    kept = [p for p in items if p["status"] in KEPT and start <= (p.get("closed") or "") <= day]
    late = [p for p in items if p["status"] == "open" and p.get("due") and p["due"] < day]
    soon = [p for p in items if p["status"] == "open" and p.get("due") and day <= p["due"] <= ahead]
    soon.sort(key=lambda p: p["due"])
    mine = sum(1 for p in made if p.get("direction") == "mine")
    out = [f"Your week, {start} to {day}",
           f"Made: {len(made)}" + (f" ({mine} by you, {len(made) - mine} to you)" if made else ""),
           f"Kept: {len(kept)}"]
    out += [f"- {remind.line(dict(p, due=None), today)} (kept {p['closed']})" for p in kept]  # no "was due" on kept ones
    out.append(f"Still late: {len(late)}")
    out += [f"- {remind.line(p, today)}" for p in late]
    out.append(f"Coming up in the next 7 days: {len(soon)}")
    out += [f"- {remind.line(p, today)} (due {p['due']})" for p in soon]
    out.append("Score: " + score(items, today)["line"])
    return "\n".join(out)
