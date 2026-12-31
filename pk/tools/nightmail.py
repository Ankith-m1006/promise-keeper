"""Nightmail email. config.json: nightmail_from is the usual sender, on a domain verified in Nightmail.
https://nightmail.dev/openapi.json"""
from . import tool
from ._util import call, tidy
from .resend import PARAMS, fields, preview


@tool("nightmail", "write", "Send an email from the owner's own domain through Nightmail.", PARAMS, ["cc", "sender"],
      preview("Nightmail", "nightmail"))
def nightmail_send(to, subject, text, cc="", sender=""):
    frm, who, copy, subject = fields("nightmail", to, subject, cc, sender)
    r = call("nightmail", "POST", "/v1/emails/send", tidy(**{"from": frm, "to": who, "cc": copy, "subject": subject, "text": text}))
    return tidy(status=r.get("status"), id=r.get("id"))  # "queued": accepted, not delivered yet
