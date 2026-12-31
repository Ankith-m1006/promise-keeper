"""Postmark email. config.json: postmark_from is the usual sender, a verified Sender Signature or domain.
https://postmarkapp.com/developer/api/email-api"""
from . import tool
from ._util import call, fail, tidy
from .resend import PARAMS, fields, preview


@tool("postmark", "write", "Send an email from the owner's verified address through Postmark.", PARAMS, ["cc", "sender"],
      preview("Postmark", "postmark"))
def postmark_send(to, subject, text, cc="", sender=""):
    frm, who, copy, subject = fields("postmark", to, subject, cc, sender)
    r = call("postmark", "POST", "/email", tidy(From=frm, To=", ".join(who), Cc=", ".join(copy), Subject=subject, TextBody=text,
                                                MessageStream="outbound"), {"Accept": "application/json"})
    if r.get("ErrorCode"):
        raise fail("postmark", r.get("Message") or "the email was not accepted")
    return tidy(sent=True, id=r.get("MessageID"))
