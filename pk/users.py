"""Phone accounts: every app install registers once and gets its own private ledger.

PK_HOME/users.json maps sha256(token) -> {"id", "created", "device", "app_version", "last_seen"}. The token itself
is only ever in the register reply, never on disk. A user's promises live in PK_HOME/users/<id>/promises.json.

A Store is where one caller's promises live. The owner's Store is PK_HOME (with Box and GitHub); a user's Store is
their own folder and has owner=False, so nothing that checks store.owner ever reaches the owner's config or connectors.
"""
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import shutil
import threading
import time

from . import ledger

LOCK = threading.Lock()  # users.json: one read-change-write at a time
ID = re.compile(r"^u_[0-9a-f]{12}$")
MAX_USERS = 500
REGISTER_PER_HOUR = 10
SEEN_EVERY = 60  # seconds: last_seen is written at most once a minute per user
_recent = {}  # client IP -> times of its registrations in the last hour (in memory: a restart forgets it)


class Gone(Exception):
    """The account was deleted while a request for it was still running."""


class Store:
    """One caller's promises. home=None is the owner's PK_HOME."""

    def __init__(self, home=None, owner=False, user=None):
        self.home, self.owner, self.user = home, owner, user

    def load(self):
        return ledger.load(self.home)

    def save(self, items):
        if not self.owner and not exists(self.user["id"]):
            raise Gone("this account was deleted")
        ledger.save(items, self.home)


def owner_store():
    return Store(None, owner=True)


def now_iso():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _file():
    return ledger.path("users.json")


def load():
    try:
        with open(_file()) as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}  # nobody has registered yet
    # anything else (damaged or unreadable file) must stop here: carrying on as "empty" would let the next
    # registration overwrite every account
    if not isinstance(data, dict):
        raise ValueError("users.json is damaged")
    return data


def _save(data):
    """Atomic and owner-only: write a 0600 tmp file, then os.replace."""
    tmp = _file() + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        os.fchmod(f.fileno(), 0o600)
        json.dump(data, f, indent=1)
    os.replace(tmp, _file())


def home_of(uid):
    if not ID.match(uid or ""):
        raise ValueError(f"not a user id: {uid!r}")
    return os.path.join(ledger.HOME, "users", uid)


def store_for(user):
    home = home_of(user["id"])
    os.makedirs(os.path.dirname(home), mode=0o700, exist_ok=True)
    os.makedirs(home, mode=0o700, exist_ok=True)
    os.chmod(home, 0o700)
    return Store(home, owner=False, user=user)


class Limit(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def register(ip, device="", app_version="", max_users=MAX_USERS, per_hour=REGISTER_PER_HOUR, clock=time.time):
    """A new account. Returns (token, user). Raises Limit(429) for too many from one IP, Limit(503) when full."""
    with LOCK:
        t = clock()
        recent = [x for x in _recent.get(ip, []) if t - x < 3600]
        if len(recent) >= per_hour:
            _recent[ip] = recent
            raise Limit(429, "Too many new accounts from this network. Try again later.")
        data = load()
        if len(data) >= max_users:
            raise Limit(503, "This server is full.")
        ids = {u.get("id") for u in data.values()}
        uid = "u_" + secrets.token_hex(6)
        while uid in ids:
            uid = "u_" + secrets.token_hex(6)
        token = secrets.token_urlsafe(32)
        stamp = now_iso()
        user = {"id": uid, "created": stamp, "device": str(device or "")[:40],
                "app_version": str(app_version or "")[:40], "last_seen": stamp}
        data[digest(token)] = user
        _save(data)
        _recent[ip] = recent + [t]
    return token, dict(user)


def lookup(token):
    """The user this token belongs to, or None. Updates last_seen at most once a minute."""
    key = digest(token)
    with LOCK:
        data = load()
        user = data.get(key)
        if not user:
            return None
        stamp = now_iso()
        try:
            last = dt.datetime.strptime(user.get("last_seen") or "", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
            stale = (dt.datetime.now(dt.timezone.utc) - last).total_seconds() >= SEEN_EVERY
        except ValueError:
            stale = True
        if stale:
            user["last_seen"] = stamp
            _save(data)
        return dict(user)


def exists(uid):
    return any(u.get("id") == uid for u in load().values())


def delete(uid):
    """Remove the user's folder and their users.json entry. True if they existed."""
    home = home_of(uid)
    with LOCK:
        data = load()
        keys = [k for k, u in data.items() if u.get("id") == uid]
        for k in keys:
            del data[k]
        if keys:
            _save(data)
    shutil.rmtree(home, ignore_errors=True)
    return bool(keys)


def listing():
    """[(user, promise count)], oldest first. Never tokens (users.json has none)."""
    rows = []
    for u in load().values():
        try:
            n = len(ledger.load(home_of(u.get("id")))) if os.path.isdir(home_of(u.get("id"))) else 0
        except ValueError:
            n = 0
        rows.append((u, n))
    return sorted(rows, key=lambda r: r[0].get("created") or "")
