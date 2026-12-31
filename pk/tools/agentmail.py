"""AgentMail: the agent's own email inboxes. https://docs.agentmail.to/openapi.json"""
from . import tool
from ._util import LIMIT, call, count, cut, header, mail_preview, one, people, plain, seg, someone, tidy


def _row(m):
    return tidy(id=m.get("message_id"), thread=m.get("thread_id"), sender=m.get("from"), to=m.get("to"),
                subject=m.get("subject"), time=m.get("timestamp"), preview=cut(m.get("preview"), 300))


def _full(m, most=4000):
    text = m.get("extracted_text") or m.get("text") or plain(m.get("extracted_html") or m.get("html"))
    row = _row(m)
    row.pop("preview", None)
    row.update(tidy(cc=m.get("cc"), text=cut(text, most), files=[f.get("filename") for f in m.get("attachments") or []]))
    return row


@tool("agentmail", "read", "List the agent's own AgentMail inboxes, to get the inbox id the other agentmail tools need.",
      {"limit": LIMIT}, ["limit"])
def agentmail_inboxes(limit=""):
    n = count(limit)
    r = call("agentmail", "GET", "/v0/inboxes", query={"limit": n})
    return [tidy(id=i.get("inbox_id"), email=i.get("email"), name=i.get("display_name"), status=i.get("status"))
            for i in (r.get("inboxes") or [])[:n]]


@tool("agentmail", "read", "Find messages in an AgentMail inbox by words in them; leave query out for the newest ones.",
      {"inbox": "Inbox id from agentmail_inboxes", "query": "Words to look for", "limit": LIMIT}, ["query", "limit"])
def agentmail_search(inbox, query="", limit=""):
    n, path = count(limit), f"/v0/inboxes/{seg(inbox, 'inbox')}/messages"
    if query.strip():
        r = call("agentmail", "GET", path + "/search", query={"q": query.strip(), "limit": n})
    else:
        r = call("agentmail", "GET", path, query={"limit": n})
    return [_row(m) for m in (r.get("messages") or [])[:n]]


@tool("agentmail", "read", "Read one AgentMail message in full.",
      {"inbox": "Inbox id", "message": "Message id from agentmail_search"})
def agentmail_read_message(inbox, message):
    return _full(call("agentmail", "GET", f"/v0/inboxes/{seg(inbox, 'inbox')}/messages/{seg(message, 'message')}"))


@tool("agentmail", "read", "Read a whole AgentMail conversation, to see what was said before replying.",
      {"inbox": "Inbox id", "thread": "Thread id from agentmail_search"})
def agentmail_read_thread(inbox, thread):
    r = call("agentmail", "GET", f"/v0/inboxes/{seg(inbox, 'inbox')}/threads/{seg(thread, 'thread')}", query={"limit": 10})
    return tidy(id=r.get("thread_id"), subject=r.get("subject"), messages_in_thread=r.get("message_count"),
                messages=[_full(m, 1500) for m in (r.get("messages") or [])[:10]])


@tool("agentmail", "write", "Send a new email from one of the agent's AgentMail inboxes.",
      {"inbox": "Inbox id to send from", "to": "Email addresses, comma separated", "subject": "Subject line",
       "text": "The email, exactly as it will be sent", "cc": "Email addresses to copy"}, ["cc"],
      preview=lambda a: mail_preview("AgentMail", a, one(a["inbox"])))
def agentmail_send(inbox, to, subject, text, cc=""):
    body = tidy(to=someone(to), cc=people(cc, "cc"), subject=header(subject), text=text)
    r = call("agentmail", "POST", f"/v0/inboxes/{seg(inbox, 'inbox')}/messages/send", body)
    return {"sent": True, "id": r.get("message_id"), "thread": r.get("thread_id")}


@tool("agentmail", "write", "Reply to an AgentMail message, in the same conversation.",
      {"inbox": "Inbox id to reply from", "message": "Id of the message being answered",
       "to": "Who gets the reply, comma separated (normally the sender of that message)",
       "text": "The reply, exactly as it will be sent", "cc": "Email addresses to copy"}, ["cc"],
      preview=lambda a: f"Reply to message {one(a['message'])}\n" + mail_preview("AgentMail", a, one(a["inbox"]), subject=False))
def agentmail_reply(inbox, message, to, text, cc=""):
    # "to" is always sent, so the reply goes to the people the owner saw in the preview
    body = tidy(to=someone(to), cc=people(cc, "cc"), text=text)
    r = call("agentmail", "POST", f"/v0/inboxes/{seg(inbox, 'inbox')}/messages/{seg(message, 'message')}/reply", body)
    return {"sent": True, "id": r.get("message_id"), "thread": r.get("thread_id")}
