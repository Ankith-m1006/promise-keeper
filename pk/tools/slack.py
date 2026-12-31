"""Slack as the owner (the "slack" connector). slack_bot.py does the same as a bot.
https://docs.slack.dev/reference/methods"""
import re

from . import tool
from ._util import LIMIT, after, call, count, cut, fail, one, tidy

WHY = {"channel_not_found": "no such channel, or it is private and not visible here",
       "not_in_channel": "not in that channel yet: invite it with /invite first",
       "missing_scope": "the connection was not given permission for this", "ratelimited": "too many requests, try later",
       "is_archived": "that channel is archived", "msg_too_long": "the message is too long",
       "invalid_auth": "the connection has expired, connect Slack again", "token_revoked": "the connection has expired, connect Slack again"}


def _api(p, http, method, query=None, body=None):
    r = call(p, http, f"/api/{method}", body, query=query)
    if not r.get("ok"):  # Slack answers 200 for errors too
        raise fail(p, WHY.get(r.get("error"), str(r.get("error") or "no reply")))
    return r


def _pages(p, method, key, query):
    """At most 5 pages of 200, so one lookup in a huge workspace stays bounded."""
    cursor = ""
    for _ in range(5):
        r = _api(p, "GET", method, dict(query, limit=200, **({"cursor": cursor} if cursor else {})))
        yield from r.get(key) or []
        cursor = (r.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            return


def find(p, name, limit):
    n, want, out = count(limit), name.strip().lstrip("#@").lower(), []
    for c in _pages(p, "conversations.list", "channels", {"types": "public_channel", "exclude_archived": "true"}):
        if want in (c.get("name") or "").lower() or want == (c.get("id") or "").lower():
            out.append(tidy(kind="channel", id=c.get("id"), name=c.get("name"), about=cut((c.get("purpose") or {}).get("value"), 200)))
    for u in _pages(p, "users.list", "members", {}):
        f = u.get("profile") or {}
        names = [u.get("name"), u.get("real_name"), f.get("real_name"), f.get("display_name")]
        if not u.get("deleted") and (want == (u.get("id") or "").lower() or any(want in (x or "").lower() for x in names)):
            out.append(tidy(kind="person", id=u.get("id"), name=f.get("real_name") or u.get("real_name") or u.get("name"), title=f.get("title")))
    return sorted(out, key=lambda r: (r.get("name") or "").lower() != want)[:n]


def read(p, channel, limit):
    if not re.fullmatch(r"[CGD][A-Z0-9]{2,30}", channel.strip()):
        raise ValueError("channel must be an id like C0123ABCD, from the find tool")
    n = count(limit)
    r = _api(p, "GET", "conversations.history", {"channel": channel.strip(), "limit": n})
    return [tidy(sender=m.get("user") or m.get("username") or m.get("bot_id"), text=cut(m.get("text"), 1000), ts=m.get("ts"),
                 replies=m.get("reply_count")) for m in (r.get("messages") or [])[:n]]


def post(p, channel, text, thread=""):
    if not re.fullmatch(r"[CGDUW][A-Z0-9]{2,30}|#?[\w-]{1,80}", channel.strip()):
        raise ValueError("channel must be an id from the find tool, or a public channel name")
    if len(text) > 12000:
        raise ValueError(f"the message is too long: 12,000 characters at most, this is {len(text)}")
    if thread.strip() and not re.fullmatch(r"\d{6,12}\.\d{1,8}", thread.strip()):
        raise ValueError("thread must be a message ts like 1503435956.000247")
    r = _api(p, "POST", "chat.postMessage", body=tidy(channel=channel.strip(), text=text, thread_ts=thread.strip()))
    link = after(lambda: _api(p, "GET", "chat.getPermalink", {"channel": r["channel"], "message_ts": r["ts"]}).get("permalink"))
    return tidy(posted=True, channel=r.get("channel"), ts=r.get("ts"), link=link)


def post_preview(who):
    def show(a):
        c = a["channel"].strip()
        kind = "direct message to person" if re.fullmatch(r"[UW][A-Z0-9]{2,30}", c) else "message to"
        reply = f", as a reply to message {one(a['thread'].strip())}" if a.get("thread", "").strip() else ""
        return f"Slack {kind} {one(c)}, {who}{reply}:\n\n{a['text']}"
    return show


FIND = {"name": "Part of a channel's or person's name, or an id", "limit": LIMIT}
READ = {"channel": "Channel id from the find tool, like C0123ABCD", "limit": LIMIT}
POST = {"channel": "Channel id, public channel name, or a person's id for a direct message",
        "text": "The message, exactly as it will appear", "thread": "ts of the message to reply to, for a thread reply"}


@tool("slack", "read", "Find a Slack channel or person by name, to get the id for reading or posting as the owner.", FIND, ["limit"])
def slack_find(name, limit=""):
    return find("slack", name, limit)


@tool("slack", "read", "Read the latest messages in a Slack channel the owner can see, newest first.", READ, ["limit"])
def slack_read(channel, limit=""):
    return read("slack", channel, limit)


@tool("slack", "read", "Search all Slack messages the owner can see, for example for a promise or a topic.",
      {"query": "Words, or a Slack search such as from:@ravi in:#sales", "limit": LIMIT}, ["limit"])
def slack_search(query, limit=""):
    n = count(limit)
    r = _api("slack", "GET", "search.messages", {"query": query, "count": n, "sort": "timestamp"})
    return [tidy(sender=m.get("username") or m.get("user"), channel=(m.get("channel") or {}).get("name"),
                 channel_id=(m.get("channel") or {}).get("id"), text=cut(m.get("text"), 1000), ts=m.get("ts"), link=m.get("permalink"))
            for m in ((r.get("messages") or {}).get("matches") or [])[:n]]


@tool("slack", "write", "Post a Slack message as the owner, in their own name.", POST, ["thread"], preview=post_preview("in your name"))
def slack_post(channel, text, thread=""):
    return post("slack", channel, text, thread)
