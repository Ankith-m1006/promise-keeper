"""Slack as a bot. Same calls as slack.py, but it reads only channels it was invited to and posts under its own name."""
from . import tool
from .slack import FIND, POST, READ, find, post, post_preview, read


@tool("slack_bot", "read", "Find a Slack channel or person by name, for reading or posting as the bot.", FIND, ["limit"])
def slack_bot_find(name, limit=""):
    return find("slack_bot", name, limit)


@tool("slack_bot", "read", "Read the latest messages in a Slack channel the bot was invited to, newest first.", READ, ["limit"])
def slack_bot_read(channel, limit=""):
    return read("slack_bot", channel, limit)


@tool("slack_bot", "write", "Post a Slack message as the bot, not in the owner's name.", POST, ["thread"],
      preview=post_preview("from the bot"))
def slack_bot_post(channel, text, thread=""):
    return post("slack_bot", channel, text, thread)
