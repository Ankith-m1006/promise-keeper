"""Settings: which apps Promise Keeper may read (each on or off), and where reminders go."""
import json

from . import ledger

DEFAULT = {
    "sources": {"github": False, "gmail": False, "sample": False},
    "notify": [],
    "box": False,
    "last_scan": None,
    "lookback_days": 7,
    "agent": False,  # true: the morning run also prepares actions for promises that are due
    "brain_daily": 200,  # model calls a day, at most
}


def load():
    try:
        with open(ledger.path("config.json")) as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    out = json.loads(json.dumps(DEFAULT))
    out.update({k: v for k, v in cfg.items() if k != "sources"})
    out["sources"].update(cfg.get("sources", {}))
    return out


def save(cfg):
    with open(ledger.path("config.json"), "w") as f:
        json.dump(cfg, f, indent=1)
