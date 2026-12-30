"""Calls to Sprites connectors. The key never lives on the Sprite: we call the gateway with no auth header and
the gateway adds the credential. Off a Sprite (PK_FAKE=1) calls go to fixtures/ so the agent can be tested."""
import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request

FAKE = os.environ.get("PK_FAKE") == "1"
_BASES = {}


class NotConnected(Exception):
    pass


def base(provider):
    if provider in _BASES:
        return _BASES[provider]
    env = os.environ.get(f"PK_GATEWAY_{provider.upper()}")
    if env:
        _BASES[provider] = env.rstrip("/")
        return _BASES[provider]
    try:
        out = subprocess.run(["sprite-env", "connectors", "find", provider], capture_output=True, text=True,
                             timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        raise NotConnected(f"{provider}: not on a Sprite (no sprite-env)")
    for line in out.splitlines() or [out]:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("match") == "connected" and d.get("connector", {}).get("gateway_base_url"):
            _BASES[provider] = d["connector"]["gateway_base_url"].rstrip("/")
            return _BASES[provider]
    raise NotConnected(f"{provider}: no connected connector ({out.strip()[:200]})")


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
        raise RuntimeError(f"{provider} {method} {path}: {e.code} {e.read()[:300]!r}")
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
        return TABLES[provider].get(f"{method} {path.split('?')[0]}", {})
    f = os.path.join(FIX, f"{provider}.json")
    try:
        with open(f) as fh:
            table = json.load(fh)
    except OSError:
        table = {}
    key = f"{method} {path.split('?')[0]}"
    return table.get(key, {})
