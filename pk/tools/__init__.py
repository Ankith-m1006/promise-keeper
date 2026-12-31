"""What the agent can do. Each connector is one module here, and each thing it can do is one Tool.

A module looks like this (pk/tools/slack.py):

    from . import tool
    from .. import gateway

    @tool("slack", "write", "Post a message to a Slack channel.",
          {"channel": "Channel name or id", "text": "The message, exactly as it will appear"},
          preview=lambda a: f"Slack #{a['channel']}: {a['text']}")
    def slack_post(channel, text):
        r = gateway.request("slack", "POST", "/api/chat.postMessage", {"channel": channel, "text": text})
        return {"ok": r.get("ok"), "link": ...}

kind "read" looks something up and may run on its own. kind "own" changes only the owner's own promise list on this
Sprite; it also runs on its own, and shows in the activity log. kind "write" changes something outside this Sprite (sends,
posts, creates, deletes): it never runs until the owner approves that exact call, with those exact arguments.
A tool is offered to the model only while its connector is connected.
"""
import importlib
import pkgutil
from concurrent.futures import ThreadPoolExecutor

from .. import gateway

TOOLS = {}


class Tool:
    def __init__(self, fn, provider, kind, about, params, optional, preview):
        if kind not in ("read", "own", "write"):
            raise ValueError(f"{fn.__name__}: kind must be read, own or write")
        if kind == "own" and provider != "self":
            raise ValueError(f"{fn.__name__}: only the promise list itself is \"own\"; anything outside is a write")
        if kind == "write" and preview is None:
            raise ValueError(f"{fn.__name__}: a write tool needs a preview, so the owner sees what they approve")
        self.name, self.fn, self.provider, self.kind = fn.__name__, fn, provider, kind
        self.about, self.params, self.optional, self.preview = about, params, set(optional), preview

    def check(self, args):
        """The arguments as strings we expect, or ValueError. The model's output is never trusted."""
        args = dict(args or {})
        extra = set(args) - set(self.params)
        missing = [k for k in self.params if k not in self.optional and not str(args.get(k) or "").strip()]
        if extra or missing:
            raise ValueError(f"{self.name}: " + "; ".join(
                ([f"missing {', '.join(missing)}"] if missing else []) + ([f"unknown {', '.join(sorted(extra))}"] if extra else [])))
        return {k: str(v) for k, v in args.items() if v is not None}

    def run(self, args):
        return self.fn(**self.check(args))


def tool(provider, kind, about, params, optional=(), preview=None):
    """Register a function as a tool. params: {name: what it is}; every value is a string."""
    def wrap(fn):
        t = Tool(fn, provider, kind, about, params, optional, preview)
        if t.name in TOOLS:
            raise ValueError(f"two tools are called {t.name}")
        TOOLS[t.name] = t
        return fn
    return wrap


def load_all():
    """Import every module in this folder once, so their tools register."""
    for m in pkgutil.iter_modules(__path__):
        importlib.import_module(f"{__name__}.{m.name}")
    return TOOLS


def connected(provider):
    if provider == "self":  # the agent's own promises: no connector needed
        return True
    try:
        gateway.base(provider)
        return True
    except gateway.NotConnected:
        return False


def connected_all(providers):
    """{provider: connected}, asked side by side: each question is a slow command on the Sprite."""
    providers = sorted(providers)
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(providers, pool.map(connected, providers)))


def available():
    """The tools whose connector is connected right now."""
    load_all()
    up = connected_all({t.provider for t in TOOLS.values()})
    return {n: t for n, t in TOOLS.items() if up[t.provider]}
