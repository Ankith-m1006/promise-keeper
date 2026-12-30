"""python3 -m pk scan | morning | recap [--send] | notify-test | serve [port] | ask "what did I promise Ravi?" | on <app> | off <app>"""
import sys

from . import agent, config, ledger, remind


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
        print("sent to:", ", ".join(sent) or "nowhere (no notify channel on)")
    elif cmd == "recap":
        send = "--send" in argv[2:]
        text, sent = agent.recap(send=send)
        print(text)
        if send:
            print("sent to:", ", ".join(sent) or "nowhere (no notify channel on)")
    elif cmd == "notify-test":
        sent = remind.notify("Promise Keeper test: reminders reach you here.", config.load(), force=True)
        print("sent to:", ", ".join(sent) or "nowhere (no notify channel on)")
    elif cmd == "ask":
        for p in ledger.ask(ledger.load(), " ".join(argv[2:]))[:5]:
            print(f"- [{p['status']}] {p['person']}: {p['what']} (said {p['sent']}: \"{p['quote']}\") {p.get('link', '')}")
    elif cmd in ("on", "off"):
        cfg = config.load()
        cfg["sources"][argv[2]] = cmd == "on"
        config.save(cfg)
        print(argv[2], cmd)
    elif cmd == "serve":
        from . import web
        web.serve(int(argv[2]) if len(argv) > 2 else 8080)
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv)
