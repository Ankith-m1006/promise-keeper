"""Pushover: a notification on the owner's own phone. config.json: pushover_user is the user key from pushover.net.
It only reaches the owner, but it still leaves the Sprite, so it is a write. https://pushover.net/api"""
import re

from . import tool
from ._util import call, fail, header, setting, shown, tidy

NAME = "Promise Keeper"


@tool("pushover", "write", "Send a notification to the owner's phone, for something they must see now.",
      {"text": "The notification, 1,024 characters at most", "title": "Short title (default Promise Keeper)"}, ["title"],
      preview=lambda a: f"Notification to your own phone\nTitle: {shown(header, a.get('title') or NAME, 'title')}\n\n{a['text']}")
def pushover_notify(text, title=""):
    user = setting("pushover_user")
    if not re.fullmatch(r"[A-Za-z0-9]{30}", user):
        raise ValueError("set pushover_user in config.json to your 30-character Pushover user key")
    if len(text) > 1024:
        raise ValueError(f"Pushover allows 1,024 characters, this is {len(text)}")
    r = call("pushover", "POST", "/1/messages.json", {"user": user, "title": header(title or NAME, "title"), "message": text})
    if r.get("status") != 1:
        raise fail("pushover", "; ".join(r.get("errors") or []) or "the notification was not accepted")
    return tidy(sent=True, id=r.get("request"))
