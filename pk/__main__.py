"""python3 -m pk scan | morning | recap [--send] | notify-test | serve [port] | ask "what did I promise Ravi?" | on <app> | off <app>
              | ics [id] | snooze <id> tomorrow|monday | app-token [--show] | users [--delete <id>]"""
import sys

from . import agent, config, ledger, remind


def _nowhere():
    on = config.load().get("notify") or []
    return f"nothing to send today (reminders go to: {', '.join(on)})" if on else "nowhere (no reminder channel switched on)"


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "help"
    if cmd == "scan":
        new, errors = agent.scan()
        for p in new:
            print(remind.line(p, __import__("datetime").date.today()), "| due", p.get("due") or "-")
        print(f"{len(new)} new promise(s).", ("Errors: " + str(errors)) if errors else "")
    elif cmd == "morning":
        text, sent = agent.morning()
        print(text)
        print("sent to:", ", ".join(sent) or _nowhere())
    elif cmd == "recap":
        send = "--send" in argv[2:]
        text, sent = agent.recap(send=send)
        print(text)
        if send:
            print("sent to:", ", ".join(sent) or _nowhere())
    elif cmd == "notify-test":
        sent = remind.notify("Promise Keeper test: reminders reach you here.", config.load(), force=True)
        print("sent to:", ", ".join(sent) or _nowhere())
    elif cmd == "ask":
        for p in ledger.ask(ledger.load(), " ".join(argv[2:]))[:5]:
            print(f"- [{p['status']}] {p['person']}: {p['what']} (said {p['sent']}: \"{p['quote']}\") {p.get('link', '')}")
    elif cmd in ("on", "off"):
        cfg = config.load()
        cfg["sources"][argv[2]] = cmd == "on"
        config.save(cfg)
        print(argv[2], cmd)
    elif cmd == "ics":
        from . import ical
        items = ledger.load()
        if len(argv) > 2:
            p = next((x for x in items if x["id"] == argv[2]), None)
            if not p or not p.get("due"):
                print("No promise with a date has id", argv[2])
                return 1
            sys.stdout.write(ical.one(p))
        else:
            sys.stdout.write(ical.feed(items))
    elif cmd == "snooze":
        if len(argv) < 4:
            print("usage: python3 -m pk snooze <id> tomorrow|monday")
            return 1
        items = ledger.load()
        try:
            p = ledger.snooze(items, argv[2], argv[3])
        except ValueError as e:
            print(e)
            return 1
        if not p:
            print("No promise has id", argv[2])
            return 1
        ledger.save(items)
        print(f"{p['what']}: {p['due_words']} (was {p['snoozed_from'] or 'no date'})")
    elif cmd == "app-token":
        import os
        import secrets
        cfg = config.load()
        if "--show" in argv[2:]:
            tok = os.environ.get("PK_APP_TOKEN") or cfg.get("app_token")
            if not tok:
                print("No app token yet. Make one with: python3 -m pk app-token")
                return 1
            print(tok)
            return 0
        if cfg.get("app_token"):
            print("Replacing the old app token: the app must be given the new one.")
        cfg["app_token"] = secrets.token_urlsafe(32)
        config.save(cfg)
        os.chmod(ledger.path("config.json"), 0o600)  # the token sits in here: owner only
        print(cfg["app_token"])
        print("Put this in the Android app. It is shown once (python3 -m pk app-token --show prints it again).")
        if os.environ.get("PK_APP_TOKEN"):
            print("Note: PK_APP_TOKEN is set in the environment and wins over this one.")
    elif cmd == "users":
        from . import users
        args = argv[2:]
        if args[:1] == ["--delete"]:
            if len(args) < 2:
                print("usage: python3 -m pk users --delete <id>")
                return 1
            try:
                gone = users.delete(args[1])
            except ValueError as e:
                print(e)
                return 1
            print(f"deleted {args[1]}" if gone else f"no user has id {args[1]}")
            return 0 if gone else 1
        rows = users.listing()
        for u, n in rows:
            print(f"{u['id']}  created {u.get('created')}  last seen {u.get('last_seen')}  {n} promise(s)"
                  f"  {u.get('device') or ''} {u.get('app_version') or ''}".rstrip())
        print(f"{len(rows)} user(s).")
    elif cmd == "serve":
        from . import web
        web.serve(int(argv[2]) if len(argv) > 2 else 8080)
    else:
        print(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
