"""python3 -m pk scan | morning | recap [--send] | notify-test | serve [port] | ask "what did I promise Ravi?" | on <app> | off <app>
              | ics [id] | snooze <id> tomorrow|monday"""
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
    elif cmd == "serve":
        from . import web
        web.serve(int(argv[2]) if len(argv) > 2 else 8080)
    else:
        print(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
