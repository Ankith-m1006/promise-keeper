"""Resend email, and what the three plain email senders (Resend, Postmark, Nightmail) share.
config.json: resend_from is the usual sender, on a domain verified in Resend.
https://resend.com/docs/api-reference/emails/send-email"""
from . import tool
from ._util import call, header, mail_preview, people, sender_of, shown, someone, tidy

PARAMS = {"to": "Email addresses, comma separated", "subject": "Subject line", "text": "The email, exactly as it will be sent",
          "cc": "Email addresses to copy", "sender": "From address; the owner's usual one if left out"}


def preview(via, provider):
    return lambda a: mail_preview(via, a, shown(sender_of, provider, a.get("sender")))


def fields(provider, to, subject, cc, sender):
    return sender_of(provider, sender), someone(to), people(cc, "cc"), header(subject)


@tool("resend", "write", "Send an email from the owner's own domain through Resend.", PARAMS, ["cc", "sender"], preview("Resend", "resend"))
def resend_send(to, subject, text, cc="", sender=""):
    frm, who, copy, subject = fields("resend", to, subject, cc, sender)
    r = call("resend", "POST", "/emails", tidy(**{"from": frm, "to": who, "cc": copy, "subject": subject, "text": text}))
    return tidy(sent=True, id=r.get("id"))
