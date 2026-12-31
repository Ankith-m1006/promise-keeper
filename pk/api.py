"""The JSON API for the Android app: it sends what is on the phone screen (or text shared to it) and gets the
promises back. POST /api/register (no auth) gives each app install its own token and its own private ledger; every
other /api/* route needs "Authorization: Bearer <token>". The owner's token (python3 -m pk app-token) acts on the owner's
ledger with Box and GitHub; a registered phone's token acts only on that phone's own ledger (see pk/users.py)."""
import datetime as dt
import hmac
import importlib
import json
import os
import re
import sys
import urllib.parse

from . import act, box, brain, config, connectors, ledger, users
from . import agree
from .extract import find_promises

MAX_BODY = 2 * 1024 * 1024
_DRAIN_LIMIT = 16 * 1024 * 1024  # an oversized body up to this is read and thrown away so the 413 reaches the app
KEPT_DAYS = 30
LOCK = ledger.LOCK  # the server is threaded: one ledger load-change-save at a time (any caller's)
FIELDS = ("id", "direction", "person", "who", "what", "quote", "due", "due_words", "due_time", "status", "source", "subject",
          "link", "sent", "app_label", "closed")


class Error(Exception):
    def __init__(self, code, message, **more):
        super().__init__(message)
        self.code, self.message, self.more = code, message, more


def app_token():
    """The env PK_APP_TOKEN wins; otherwise config "app_token". Empty means the API is shut."""
    return os.environ.get("PK_APP_TOKEN") or config.load().get("app_token") or ""


def check_auth(header):
    """The caller's Store: the owner's (owner token) or a registered phone's own (token found by its sha256)."""
    want = app_token()
    m = re.match(r"^Bearer\s+(\S+)\s*$", header or "")
    if not m:
        if not want:
            raise Error(401, "no app token is set on the Sprite: run python3 -m pk app-token, or register the app")
        raise Error(401, "missing Authorization: Bearer <token>")
    given = m.group(1)
    if want and hmac.compare_digest(given.encode(), want.encode()):
        return users.owner_store()
    user = users.lookup(given)
    if user:
        return users.store_for(user)
    raise Error(401, "wrong token")


def client_ip(h):
    fwd = (h.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return fwd or h.client_address[0]


def register(h):
    body = _read_json(h, allow_empty=True)
    cfg = config.load()  # the server's own limits; the new user never reads or writes this file
    try:
        token, user = users.register(client_ip(h), body.get("device"), body.get("app_version"),
                                     max_users=int(cfg.get("max_users") or users.MAX_USERS),
                                     per_hour=int(cfg.get("register_per_hour") or users.REGISTER_PER_HOUR))
    except users.Limit as e:
        raise Error(e.code, e.message)
    return send(h, 201, {"token": token, "user": user["id"]})


def me(store):
    items = store.load()
    if store.owner:
        return {"user": "owner", "created": None, "promises": len(items), "owner": True}
    return {"user": store.user["id"], "created": store.user.get("created"), "promises": len(items), "owner": False}


def delete_me(store):
    if store.owner:
        raise Error(403, "the owner's account can't be deleted from the app")
    with LOCK:
        users.delete(store.user["id"])
    return {"deleted": True}


def out(p):
    """A promise as the app sees it."""
    d = {k: p.get(k) for k in FIELDS}
    d["who"] = ledger.who(p)
    return d


def _screen():
    try:
        return importlib.import_module("pk.screen")
    except ImportError:
        raise Error(503, "the screen reader (pk/screen.py) is not installed on this Sprite")


def _resolve(items, p):
    """The ledger's own copy of a promise just found: same id, same person and words, or the open twin it joined."""
    for q in items:
        if q["id"] == p["id"]:
            return q
    for q in items:
        if q["person"].lower() == p["person"].lower() and q["what"].lower() == p["what"].lower():
            return q
    for q in items:
        if q["status"] == "open" and q["direction"] == p["direction"] and q["what"].lower() == p["what"].lower() \
                and q.get("quote", "").lower() == p.get("quote", "").lower():
            return q
    return p


def run(payload, store):
    """screen.messages -> find_promises -> close_kept -> add, per message; then save and (owner only) copy to Box."""
    try:
        msgs = _screen().messages(payload)
    except Error:
        raise
    except ValueError as e:
        raise Error(400, f"could not read that: {e}"[:300])
    if not isinstance(msgs, list):
        raise Error(500, "screen reader gave no message list")
    day = str(payload.get("captured_at") or payload.get("shared_at") or "")[:10]
    try:
        today = dt.date.fromisoformat(day)
    except ValueError:
        today = dt.date.today()
    agreed = {id(m): p for m, p in agree.find(msgs, today)}  # "Will you join?" / "Yes"
    with LOCK:
        items = store.load()
        found, new, kept = [], [], []
        for msg in sorted(msgs, key=lambda m: str(m.get("date", ""))):
            ps = find_promises(msg)
            if id(msg) in agreed:
                ps = agree.merge(ps, agreed[id(msg)]) if ps else [agreed[id(msg)]]
            label = msg.get("app_label") or payload.get("app_label") or ""
            app = msg.get("app") or payload.get("app") or ""
            for p in ps:
                p["app_label"], p["app"] = label, app
            kept += ledger.close_kept(items, msg)
            new += ledger.add(items, ps)
            found += ps
        store.save(items)
        res, seen = [], set()
        for p in found:
            q = _resolve(items, p)
            if q["id"] not in seen:
                seen.add(q["id"])
                res.append(out(q))
        new_ids = {p["id"] for p in new}
        body = {"found": res, "new": len(new), "already_had": len([r for r in res if r["id"] not in new_ids]),
                "kept": [out(p) for p in kept]}
        if store.owner and config.load().get("box") and (new or kept):  # Box is the owner's, never a phone user's
            try:
                box.sync(items, new)
            except Exception as e:  # Box being down never loses the capture: it is already saved on the Sprite
                body["box_error"] = str(e)[:200]
                print("box sync failed:", e, file=sys.stderr, flush=True)
    return body


def listing(store, today=None):
    today = today or dt.date.today()
    since = (today - dt.timedelta(days=KEPT_DAYS)).isoformat()
    items = store.load()
    keep = [p for p in items if p["status"] == "open"
            or (p["status"] in ("kept", "done") and (p.get("closed") or "") >= since)]
    return {"promises": [out(p) for p in keep], "today": today.isoformat()}


def set_status(store, pid, body):
    status = body.get("status")
    if status not in ("done", "dropped", "open"):
        raise Error(400, 'status must be "done", "dropped" or "open"')
    with LOCK:
        items = store.load()
        p = ledger.set_status(items, pid, status)
        if not p:
            raise Error(404, f"no promise has id {pid}")
        store.save(items)
    return {"ok": True, "promise": out(p)}


def snooze(store, pid, body):
    to = body.get("to")
    if to not in ("tomorrow", "monday"):
        raise Error(400, 'to must be "tomorrow" or "monday"')
    with LOCK:
        items = store.load()
        p = ledger.snooze(items, pid, to)
        if not p:
            raise Error(404, f"no promise has id {pid}")
        store.save(items)
    return {"ok": True, "promise": out(p)}


def agent_error(e):
    """The agent's own errors, as (code, message) for the app and the page. None: not one of them."""
    for kind, code in ((act.NotOwner, 403), (act.NotFound, 404), (act.Conflict, 409), (brain.NoBrain, 503), (brain.Cap, 429),
                       (brain.BrainError, 502), (ValueError, 400)):
        if isinstance(e, kind):
            return code, str(e)
    return None


def agent_route(parts):
    return parts[:1] == ["agent"] or (len(parts) == 3 and parts[0] == "promises" and parts[2] == "work")


def agent_call(h, method, parts, store):
    """/api/agent/* and /api/promises/<id>/work. The first line is the lock: the agent, the model and every connector
    belong to the owner, so a phone user's request ends here, before anything is read."""
    if not store.owner:
        raise Error(403, "the agent is only for the owner of this Sprite")
    try:
        if method == "GET" and parts == ["agent", "actions"]:
            return {"actions": act.actions()}
        if method == "GET" and parts == ["agent", "activity"]:
            return {"activity": act.activity()}
        if method == "GET" and parts == ["agent", "connectors"]:
            return connectors.listing()
        if method == "POST" and parts == ["agent", "ask"]:
            body = _read_json(h)
            if not isinstance(body.get("text"), str) or not body["text"].strip():
                raise Error(400, "text is missing")
            if not isinstance(body.get("history") or [], list):
                raise Error(400, "history must be a list")
            return act.ask(body["text"], body.get("history"), store)
        if method == "POST" and parts[0] == "promises":
            return act.work_on(parts[1], store)
        if method == "POST" and len(parts) == 4 and parts[1] == "actions" and parts[3] in ("approve", "dismiss", "edit"):
            body = _read_json(h, allow_empty=parts[3] != "edit")
            if parts[3] == "approve":
                return {"action": act.approve(parts[2], body.get("seen"), store)}
            if parts[3] == "dismiss":
                return {"action": act.dismiss(parts[2], store)}
            return {"action": act.edit(parts[2], body.get("args"), store)}
    except Error:
        raise
    except Exception as e:
        known = agent_error(e)
        if not known:
            raise
        more = {"setup_url": e.link} if isinstance(e, brain.NoBrain) else {}
        raise Error(*known, **more)
    raise Error(404, "no such API route")


def _read_json(h, allow_empty=False):
    try:
        n = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        raise Error(400, "bad Content-Length")
    if n > MAX_BODY:
        if n <= _DRAIN_LIMIT:
            left = n
            while left > 0:
                chunk = h.rfile.read(min(65536, left))
                if not chunk:
                    break
                left -= len(chunk)
        h.close_connection = True
        raise Error(413, f"body is over {MAX_BODY // (1024 * 1024)} MB")
    raw = h.rfile.read(n) if n else b""
    if allow_empty and not raw.strip():
        return {}
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise Error(400, "body is not valid JSON")
    if not isinstance(body, dict):
        raise Error(400, "body must be a JSON object")
    return body


def handle(h, method):
    """Answer one /api/* request on the web handler h."""
    path = urllib.parse.urlparse(h.path).path.rstrip("/")
    try:
        parts = [urllib.parse.unquote(x) for x in path.split("/")[2:]]  # "/api/promises/x/status" -> [promises, x, status]
        if method == "POST" and parts == ["register"]:
            return register(h)
        store = check_auth(h.headers.get("Authorization"))
        if agent_route(parts):
            return send(h, 200, agent_call(h, method, parts, store))
        if parts == ["me"] and method in ("GET", "DELETE"):
            return send(h, 200, me(store) if method == "GET" else delete_me(store))
        if method == "GET" and parts == ["promises"]:
            return send(h, 200, listing(store))
        if method == "POST" and parts in (["capture"], ["text"]):
            body = _read_json(h)
            if parts == ["text"]:
                if not isinstance(body.get("text"), str) or not body["text"].strip():
                    raise Error(400, "text is missing")
                body = {k: body.get(k) for k in ("app", "app_label", "text", "shared_at")}
            elif not isinstance(body.get("blocks"), list):
                raise Error(400, "blocks must be a list")
            return send(h, 200, run(body, store))
        if method == "POST" and len(parts) == 3 and parts[0] == "promises" and parts[2] in ("status", "snooze"):
            body = _read_json(h)
            fn = set_status if parts[2] == "status" else snooze
            return send(h, 200, fn(store, parts[1], body))
        raise Error(404, "no such API route")
    except Error as e:
        send(h, e.code, dict({"error": e.message}, **e.more))
    except users.Gone:  # the account was deleted while this request was on its way
        send(h, 401, {"error": "wrong token"})
    except Exception as e:  # the app always gets JSON back
        print("api error:", repr(e), file=sys.stderr, flush=True)
        send(h, 500, {"error": "server error"})


def send(h, code, obj):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    h.send_response(code)
    h.send_header("Content-Type", "application/json; charset=utf-8")
    h.send_header("Content-Length", str(len(data)))
    h.send_header("Cache-Control", "no-store")
    if code == 401:
        h.send_header("WWW-Authenticate", 'Bearer realm="promise-keeper"')
    if getattr(h, "close_connection", False):
        h.send_header("Connection", "close")
    h.end_headers()
    h.wfile.write(data)
