"""Discord, as the owner's bot. config.json: discord_channel is the usual channel id.
https://docs.discord.com/developers/resources/message"""
import re

from . import tool
from ._util import after, call, one, setting, tidy

HEAD = {"User-Agent": "DiscordBot (https://github.com/superfly/sprites-connectors, 1.0)"}  # Discord requires this form


def _channel(value):
    return (value or "").strip() or setting("discord_channel")


@tool("discord", "write", "Post a message in a Discord channel as the owner's bot. It never pings anyone.",
      {"text": "The message, 2,000 characters at most", "channel": "Channel id (a number); the owner's usual channel if left out"},
      ["channel"], preview=lambda a: "Discord message from your bot to channel "
      f"{one(_channel(a.get('channel'))) or '[none chosen, will be refused]'}:\n\n{a['text']}")
def discord_post(text, channel=""):
    c = _channel(channel)
    if not re.fullmatch(r"[0-9]{15,22}", c):
        raise ValueError("channel must be a Discord channel id: pass one, or set discord_channel in config.json")
    if len(text) > 2000:
        raise ValueError(f"Discord allows 2,000 characters, this is {len(text)}")
    r = call("discord", "POST", f"/api/v10/channels/{c}/messages", {"content": text, "allowed_mentions": {"parse": []}}, HEAD)
    if not r.get("id"):
        return {"posted": True}
    server = after(lambda: call("discord", "GET", f"/api/v10/channels/{c}", headers=HEAD).get("guild_id"))
    return tidy(posted=True, id=r["id"], link=f"https://discord.com/channels/{server or '@me'}/{c}/{r['id']}")
