"""Every app the agent has tools for: connected or not, what it would let the agent do, and where to connect it."""
import threading

from . import brain, gateway, tools

_looking = threading.Lock()


def providers():
    return sorted({t.provider for t in tools.load_all().values()} - {"self"})


def missing():
    """The apps the agent has tools for but can't use now."""
    up = tools.connected_all(providers())
    return [p for p in up if not up[p]]


def _row(p, on):
    can = [{"tool": t.name, "kind": t.kind, "about": t.about} for t in tools.load_all().values() if t.provider == p]
    return {"provider": p, "connected": on, "can": can, "setup_url": None if p == "self" else gateway.setup_url(p)}


def listing(wait=True):
    """{"connectors": [...], "brains": [...]}. wait=False never looks anything up: connected is None until we know,
    and a look starts in the background, so the page stays quick."""
    want = providers() + brain.PROVIDERS
    up = tools.connected_all(want) if wait else {p: gateway.known(p) for p in want}
    if not wait and None in up.values() and _looking.acquire(blocking=False):
        def look():
            try:
                tools.connected_all(want)
            finally:
                _looking.release()
        threading.Thread(target=look, daemon=True).start()
    return {"connectors": [_row("self", True)] + [_row(p, up[p]) for p in providers()],
            "brains": [{"provider": p, "connected": up[p], "setup_url": gateway.setup_url(p)} for p in brain.PROVIDERS]}
