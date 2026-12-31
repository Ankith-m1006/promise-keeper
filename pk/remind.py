"""Reminders on the due day, and a draft that helps keep the promise (or chase one made to you)."""
import datetime as dt
import re

from . import config, gateway, ledger

INBOX_TITLE = "Promise Keeper: today's list"


def first(name):
    return (name or "there").split(",")[0].split("@")[0].split()[0].capitalize()


def draft(p, today):
    """The message you would send. Never sent by the agent: you copy it or open it from the page."""
    if p["direction"] == "mine":
        what = strip_due(p["what"], p)
        m = re.match(r"(?:send|share|get|forward|email|mail|pass)(?: (?:you|it|over|across|along))* (.+)", what, re.I)
        if m:
            return (f"Hi {first(p['person'])},\n\nAs promised, here is {m.group(1)} (attached).\n\n"
                    f"Let me know if you need anything else.")
        return f"Hi {first(p['person'])},\n\nQuick update: I said I would {what}, and it's done.\n\nThanks for your patience."
    late_by = (today - dt.date.fromisoformat(p["due"])).days if p.get("due") else 0
    when = f" {said_words(p)}" if said_words(p) else ""
    nudge = "Just checking in" if late_by <= 2 else "Gently following up"
    return (f"Hi {first(p['person'])},\n\n{nudge} on this: you mentioned you would {strip_due(p['what'], p)}{when}. "
            f"Any update?\n\nThanks!")


def said_words(p):
    """The time words as they were said. A snooze rewrites due_words but keeps the original in first_due_words."""
    return p["first_due_words"] if "first_due_words" in p else p.get("due_words")


def strip_due(what, p):
    w = said_words(p)
    if w and what.lower().endswith(w):
        what = what[: -len(w)].rstrip(" ,")
        for tail in (" by", " on", " before", " until"):
            if what.lower().endswith(tail):
                what = what[: -len(tail)]
    return what


def line(p, today):
    if p["direction"] == "mine":
        head = f"You promised {ledger.who(p)}: {p['what']}"
    else:
        head = f"{p['person']} promised you: {p['what']}"
    if p.get("due") and p["due"] < today.isoformat():
        head += f" (was due {p['due']})"
    return head


def today_list(items, today):
    due = ledger.due_on(items, today)
    late = ledger.late(items, today)
    for p in due + late:
        p["draft"] = draft(p, today)
    return due, late


def notify(text, cfg, day=None, force=False, guard="github_inbox_last"):
    """Send the day's list where you want it. Each channel is a connector; none is required.
    guard: the config key that keeps the github channel to one comment per date (the recap uses its own)."""
    sent = []
    for ch in cfg.get("notify", []):
        try:
            if ch == "pushover":
                gateway.request("pushover", "POST", "/1/messages.json", {"title": "Promise Keeper", "message": text[:1000]})
            elif ch == "discord":
                gateway.request("discord", "POST", f"/channels/{cfg['discord_channel']}/messages", {"content": text[:1900]})
            elif ch == "github":
                if not github_inbox(text, cfg, day or dt.date.today(), force, guard):
                    ch += " (already sent today)"
            sent.append(ch)
        except Exception as e:  # a channel that fails must not stop the others
            print("notify failed", ch, e, flush=True)
    return sent


def github_inbox(text, cfg, day, force=False, guard="github_inbox_last"):
    """One open issue in your repo; each morning's list is a comment on it, so the GitHub app on your phone
    shows it as a notification. At most one comment per date. Returns False if today was already sent."""
    repo = cfg.get("github_inbox_repo")
    if not repo:
        raise ValueError('github_inbox_repo is not set (e.g. "Ankith-m1006/promise-keeper")')
    if not force and cfg.get(guard) == day.isoformat():
        return False
    me = gateway.request("github", "GET", "/user").get("login", "")
    open_ = gateway.request("github", "GET", f"/repos/{repo}/issues", query={"state": "open", "creator": me,
                                                                             "per_page": 100}) or []
    issue = next((i for i in open_ if i.get("title") == INBOX_TITLE and "pull_request" not in i), None)
    if not issue:
        issue = gateway.request("github", "POST", f"/repos/{repo}/issues", {
            "title": INBOX_TITLE, "body": "Promise Keeper posts the day's due and late promises here as a comment "
                                          "each morning: a daily log of what is due. For an alarm on your phone, use Add to calendar on each promise."})
    body = re.sub(r"(^|[^\w])@(?=\w)", r"\1", f"{day.isoformat()}\n\n{text}")  # no @mentions
    gateway.request("github", "POST", f"/repos/{repo}/issues/{issue['number']}/comments", {"body": body[:60000]})
    if not force:
        cfg[guard] = day.isoformat()
        saved = config.load()
        saved[guard] = day.isoformat()
        config.save(saved)
    return True
