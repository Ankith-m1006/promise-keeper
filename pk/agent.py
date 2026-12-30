"""One wake of the agent: read the apps that are switched on, catch new promises, save them, remind."""
import datetime as dt
import importlib

from . import box, config, github_kept, ledger, remind, stats
from .extract import find_promises


def scan(today=None, now=None):
    today = today or dt.date.today()
    cfg = config.load()
    since = cfg.get("last_scan") or (today - dt.timedelta(days=cfg["lookback_days"])).isoformat()
    items = ledger.load()
    new, errors = [], {}
    for name, on in cfg["sources"].items():
        if not on:
            continue  # app switched off: not even opened
        try:
            src = importlib.import_module(f"pk.sources.{name}")
            for msg in sorted(src.messages(since), key=lambda m: m.get("date", "")):
                ledger.close_kept(items, msg)
                new += ledger.add(items, find_promises(msg))
        except Exception as e:
            errors[name] = str(e)[:200]
    if cfg["sources"].get("github"):
        try:  # kept on GitHub: my merged PR, or the issue closed by me (each promise at most every 6 hours)
            _, errs = github_kept.check(items, now)
            errors.update({f"github_kept {k}": v for k, v in errs.items()})
        except Exception as e:
            errors["github_kept"] = str(e)[:200]
    ledger.save(items)
    if cfg.get("box") and (new or not cfg.get("last_scan")):
        try:
            box.sync(items, new)
        except Exception as e:
            errors["box"] = str(e)[:200]
    cfg["last_scan"] = today.isoformat()
    config.save(cfg)
    return new, errors


def morning(today=None):
    today = today or dt.date.today()
    items = ledger.load()
    due, late = remind.today_list(items, today)
    ledger.save(items)
    lines = [remind.line(p, today) + (f"\n  {p['link']}" if p.get("link") else "") for p in due + late]
    text = ("Today:\n- " + "\n- ".join(lines)) if lines else "No promises due today."
    if items:
        text += "\n\n" + stats.score(items, today)["line"]
    sent = remind.notify(text, config.load(), today) if lines else []
    return text, sent


def recap(today=None, send=False):
    """The weekly recap. With send, it goes to the notify channels; the github channel keeps its own
    once-a-day key (github_recap_last), so a recap never blocks that day's morning list."""
    today = today or dt.date.today()
    text = stats.recap(ledger.load(), today)
    sent = remind.notify(text, config.load(), today, guard="github_recap_last") if send else []
    return text, sent
