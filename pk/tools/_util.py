"""Shared by the connector modules: checking what goes into a request, trimming what comes back, readable errors."""
import datetime as dt
import html
import http.client
import re
import urllib.parse

from .. import config, gateway

TEXT = 4000  # characters of one long text a tool returns
LIMIT = "How many to return, 1 to 50 (default 10)"


# ---------- calling a connector ----------
WHY = {400: "it did not accept the request", 401: "it refused the key", 402: "it needs a paid plan or more credit",
       403: "the key is not allowed to do this", 404: "not found, or not shared with this key",
       409: "it conflicts with something already there", 413: "it is too large", 422: "it did not accept the values",
       429: "too many requests or the quota is used up, try later"}
VALUE = r'"\s*:\s*\[?\s*"((?:[^"\\]|\\.){1,200})'
DETAIL = [re.compile('"(?:message|detail|error_description)' + VALUE, re.I), re.compile('"(?:error|title|details)' + VALUE, re.I)]
SECRET = re.compile(r"(?i)(\b(?:bearer|basic)\s+|(?:api[_-]?key|token|secret|password|authorization)[\"']?\s*[=:]\s*[\"']?)[^\s\"',;]{6,}"
                    r"|\b(?:xox[a-z]-|sk[-_]|ntn_|re_|tvly-|fc-|glpat-|lin_api_)[\w.-]{8,}")


def safe(text):
    """An error text with anything that looks like a credential hidden, on one line."""
    return " ".join(SECRET.sub(lambda m: (m.group(1) or "") + "[hidden]", str(text)).split())[:300]


def fail(provider, why):
    return RuntimeError(f"{provider}: {safe(why)}")


def call(provider, method, path, body=None, headers=None, raw=False, query=None):
    """gateway.request, with failures turned into one short sentence. Never repeats headers or the whole reply."""
    try:
        return gateway.request(provider, method, path, body, headers=headers, raw=raw, query=query)
    except gateway.NotConnected:
        raise
    except RuntimeError as e:
        m = re.search(r": (\d{3}) (b['\"].*)$", str(e), re.S)
        if not m:
            raise fail(provider, e) from None
        code = int(m.group(1))
        why = WHY.get(code, "it had a problem, try later" if code >= 500 else "it refused the request")
        said = next((d.group(1) for d in (p.search(m.group(2)) for p in DETAIL) if d), "")
        raise fail(provider, f"{why} ({code})" + (f": {said}" if said else "")) from None
    except (OSError, http.client.HTTPException):
        maybe = "" if method == "GET" else ". If this was a send or a change it may have gone through: check before trying again"
        raise fail(provider, "no answer" + maybe) from None
    except ValueError:
        raise fail(provider, "sent a reply that is not JSON") from None


def after(fn, default=None):
    """A nice-to-have lookup after a write. The write already happened, so its failure must not look like the write's."""
    try:
        return fn()
    except Exception:
        return default


# ---------- what goes in ----------
def seg(value, what="id", pattern=None):
    """One segment of a URL path, quoted. Ids never contain a slash or "..", so those are refused, not escaped."""
    v = str(value).strip()
    bad = not v or "/" in v or "\\" in v or ".." in v or v == "." or re.search(r"[\s\x00-\x1f\x7f]", v)
    if bad or (pattern and not re.fullmatch(pattern, v)):
        raise ValueError(f"{what} is not valid: {one(v)[:80]}")
    return urllib.parse.quote(v, safe="")


def count(limit, most=50):
    if not str(limit or "").strip():
        return min(10, most)
    try:
        return max(1, min(int(str(limit).strip()), most))
    except ValueError:
        raise ValueError(f"limit must be a number, not {one(limit)[:40]}") from None


def web_url(url):
    u = str(url).strip()
    try:
        p = urllib.parse.urlsplit(u)
        ok = p.scheme in ("http", "https") and p.hostname and "." in p.hostname and not p.username
    except ValueError:
        ok = False
    if not ok or re.search(r"[\s\x00-\x1f\x7f]", u):
        raise ValueError("url must be a public web address starting with http:// or https://")
    return u


BREAK = re.compile(r"[\x00-\x1f\x7f\u0085  ]")


def header(value, what="subject", most=250):
    """A value that becomes an email header or a title. A newline there would let it add headers of its own."""
    v = str(value)
    if BREAK.search(v):
        raise ValueError(f"{what} must be one line")
    if not v.strip() or len(v) > most:
        raise ValueError(f"{what} must be 1 to {most} characters")
    return v.strip()


ADDRESS = re.compile(r"[^\s@<>,;:\"'()\[\]\\]+@[^\s@<>,;:\"'()\[\]\\]+\.[^\s@<>,;:\"'()\[\]\\]+")


def people(text, what="to", most=20):
    """Plain email addresses from "a@x.com, b@y.com"."""
    if BREAK.search(str(text)):
        raise ValueError(f"{what} must be one line")
    out = [p.strip() for p in re.split(r"[,;]", str(text)) if p.strip()]
    bad = [p for p in out if not ADDRESS.fullmatch(p)]
    if bad:
        raise ValueError(f"{what}: not a plain email address: {one(bad[0])[:80]}")
    if len(out) > most:
        raise ValueError(f"{what}: at most {most} people")
    return out


def someone(text):
    """people(), and there must be at least one."""
    out = people(text)
    if not out:
        raise ValueError("to: no email address")
    return out


def sender_of(provider, value=""):
    """Who an email is from: the argument, else "<provider>_from" in config.json. "Name <a@b.com>" is fine."""
    v = str(value or "") if str(value or "").strip() else setting(f"{provider}_from")
    if not v:
        raise ValueError(f"no sender: pass one, or set {provider}_from in config.json")
    v = header(v, "sender")
    m = re.fullmatch(r"(?:[^<>@\",;]+ )?<([^<>]+)>", v)
    people(m.group(1) if m else v, "sender", 1)
    return v


def setting(key, default=""):
    return str(config.load().get(key) or default).strip()


def as_day(text, what="day"):
    try:
        return dt.date.fromisoformat(str(text).strip())
    except ValueError:
        raise ValueError(f"{what} must be a date like 2027-01-31") from None


def moment(text, what="time", end=False):
    """A date or date-time in the owner's time zone (or with its own offset), as an aware datetime."""
    v = str(text).strip()
    try:
        if len(v) == 10:
            d = dt.date.fromisoformat(v) + dt.timedelta(days=1 if end else 0)
            return dt.datetime(d.year, d.month, d.day).astimezone()
        return dt.datetime.fromisoformat(re.sub(r"[zZ]$", "+00:00", v)).astimezone()
    except (ValueError, OverflowError):
        raise ValueError(f"{what} must look like 2027-01-31 or 2027-01-31T15:00") from None


# ---------- what comes back ----------
def cut(text, most=TEXT):
    t = str(text or "").strip()
    return t if len(t) <= most else f"{t[:most].rstrip()} ... [cut: first {most} of {len(t)} characters]"


def plain(markup):
    """HTML to readable text, for mail that has no text part."""
    t = re.sub(r"(?is)<(script|style|head)\b.*?</\1\s*>", " ", str(markup or ""))
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t\r\xa0]+", " ", t)).strip()


def tidy(**fields):
    """A dict without its empty values."""
    return {k: v for k, v in fields.items() if v not in (None, "", [], {})}


def hits(results, most):
    """The one shape every web search returns."""
    return [{"title": cut(title, 200), "url": url or "", "snippet": cut(text, 500)} for title, url, text in results[:most]]


# ---------- previews ----------
def one(value):
    """A single-line field as the owner sees it: a hidden newline or control character is shown, not obeyed."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f‎‏ -‮⁦-⁩]",
                  lambda m: "\\n" if m.group() == "\n" else f"\\u{ord(m.group()):04x}", str(value or ""))


def shown(fn, *args):
    """A value as it will be used, or why it will be refused. A preview never fails."""
    try:
        return one(fn(*args))
    except ValueError as e:
        return f"[will be refused: {one(e)}]"


def mail_preview(via, a, frm, subject=True):
    lines = [f"Email via {via}", f"From: {frm}", "To: " + shown(lambda: ", ".join(someone(a["to"])))]
    if a.get("cc", "").strip():
        lines.append("Cc: " + shown(lambda: ", ".join(people(a["cc"], "cc"))))
    if subject:
        lines.append("Subject: " + shown(header, a["subject"]))
    return "\n".join(lines) + "\n\n" + a["text"]
