"""Calls to Sprites connectors. The key never lives on the Sprite: we call the gateway with no auth header and
the gateway adds the credential. Off a Sprite (PK_FAKE=1) calls go to fixtures/ so the agent can be tested."""
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

FAKE = os.environ.get("PK_FAKE") == "1"
_BASES = {}
_DOWN = {}  # provider -> (when we last looked, why it is not connected)
SETUP = {}  # provider -> the page where the owner connects it
_LIST = {"at": None, "up": {}}
_LIST_LOCK = threading.Lock()
LOOK_AGAIN = 60  # seconds before asking again about a connector that was not connected


class NotConnected(Exception):
    pass


class HTTPError(RuntimeError):
    """The app answered with an error. code tells a clear refusal (4xx) from "something broke" (5xx)."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def base(provider):
    if provider in _BASES:
        return _BASES[provider]
    env = os.environ.get(f"PK_GATEWAY_{provider.upper()}")
    if env:
        _BASES[provider] = env.rstrip("/")
        return _BASES[provider]
    when, why = _DOWN.get(provider, (None, ""))
    if when is not None and time.monotonic() - when < LOOK_AGAIN:
        raise NotConnected(why)
    try:
        return _find(provider)
    except NotConnected as e:
        _DOWN[provider] = (time.monotonic(), str(e))
        raise


def known(provider):
    """True or False if we already looked, None if not (never runs anything, so a page can ask freely)."""
    if provider in _BASES or os.environ.get(f"PK_GATEWAY_{provider.upper()}"):
        return True
    return False if provider in _DOWN else None


def setup_url(provider):
    return SETUP.get(provider) or "https://fly.io/dashboard"


def _connections():
    """One "connectors list", kept for LOOK_AGAIN seconds: {provider: gateway url} for what is connected. It answers for
    every app at once, where a "find" for each app took one slow command per app."""
    with _LIST_LOCK:
        if _LIST["at"] is not None and time.monotonic() - _LIST["at"] < LOOK_AGAIN:
            return _LIST["up"]
        try:
            out = subprocess.run(["sprite-env", "connectors", "list"], capture_output=True, text=True, timeout=30).stdout
            d = json.loads(out)
            rows, more = d.get("connections") or [], d.get("available") or []
        except (OSError, subprocess.TimeoutExpired):
            raise NotConnected("not on a Sprite (no sprite-env)")
        except (ValueError, AttributeError):
            raise NotConnected("the list of connectors could not be read")
        for c in more:
            link = str(c.get("setup_url") or "")
            if link.startswith("https://fly.io/"):
                SETUP[c.get("provider")] = link
        up = {}
        for c in rows:
            if c.get("provider") and c.get("gateway_base_url"):
                up.setdefault(c["provider"], c["gateway_base_url"].rstrip("/"))
        _LIST.update(at=time.monotonic(), up=up)
        return up


def _find(provider):
    up = _connections()
    if provider not in up:
        raise NotConnected(f"{provider}: not connected")
    _BASES[provider] = up[provider]
    return up[provider]


def request(provider, method, path, body=None, headers=None, raw=False, query=None):
    if FAKE:
        return _fake(provider, method, path, body, query)
    url = base(provider) + path
    if query:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(query)
    data = None
    hdrs = dict(headers or {})
    if body is not None and not isinstance(body, (bytes, bytearray)):
        data = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    elif body is not None:
        data = bytes(body)
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            payload = r.read()
    except urllib.error.HTTPError as e:
        raise HTTPError(e.code, f"{provider} {method} {path}: {e.code} {e.read()[:300]!r}")
    if raw:
        return payload
    return json.loads(payload) if payload.strip() else {}


# ---------- fixtures, for tests and the offline demo ----------
FIX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures")
SENT = []  # what the fake gateway was asked to write
TABLES = {}  # tests put a provider's replies here instead of fixtures/<provider>.json


def _fake(provider, method, path, body, query):
    SENT.append((provider, method, path, body if not isinstance(body, (bytes, bytearray)) else len(body)))
    if provider in TABLES:
        reply = TABLES[provider].get(f"{method} {path.split('?')[0]}", {})
        return reply(body) if callable(reply) else reply  # a function can answer by what was sent, or raise
    f = os.path.join(FIX, f"{provider}.json")
    try:
        with open(f) as fh:
            table = json.load(fh)
    except OSError:
        table = {}
    key = f"{method} {path.split('?')[0]}"
    return table.get(key, {})
