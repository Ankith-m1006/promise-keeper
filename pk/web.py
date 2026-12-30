"""The page on the Sprite's URL: today's promises, the open ones both ways, the app switches, and "ask"."""
import datetime as dt
import html
import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import agent, config, ledger, remind

TOKEN = os.environ.get("PK_TOKEN", "")
APPS = {"gmail": "Gmail (sent mail and replies)", "github": "GitHub comments", "sample": "Sample inbox (demo)"}

CSS = """
:root{--bg:#f6f1e7;--ink:#1d2433;--soft:#5b6475;--line:#d9cfbd;--card:#fffdf8;--due:#b3261e;--ok:#2f6b3a;--tag:#efe6d4}
@media (prefers-color-scheme:dark){:root{--bg:#171a21;--ink:#ece6da;--soft:#a3a9b6;--line:#343a46;--card:#1f232c;--due:#ff8a80;--ok:#8fd19e;--tag:#2a2f3a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 Georgia,'Iowan Old Style',serif}
main{max-width:760px;margin:0 auto;padding:28px max(16px,env(safe-area-inset-left)) 60px}
h1{font-size:30px;margin:0 0 4px}h2{font:600 13px/1 system-ui,sans-serif;letter-spacing:.02em;color:var(--soft);margin:30px 0 10px}
.sub{color:var(--soft);margin:0 0 18px}
.p{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:0 0 10px}
.p .who{font:600 14px system-ui,sans-serif}.p .what{font-size:19px;margin:2px 0 6px}
.p q{display:block;color:var(--soft);font-style:italic;margin:0 0 8px}
.meta{font:13px system-ui,sans-serif;color:var(--soft);display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.due{color:var(--due);font-weight:600}.kept{color:var(--ok);font-weight:600}
.tag{background:var(--tag);border-radius:99px;padding:1px 8px}
form.inline{display:inline}button,input[type=text]{font:14px system-ui,sans-serif}
button{border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:8px;padding:5px 10px;cursor:pointer}
button:hover{border-color:var(--ink)}
details{margin-top:8px}pre{white-space:pre-wrap;background:var(--tag);padding:10px;border-radius:8px;font:13px/1.45 ui-monospace,monospace}
.ask{display:flex;gap:8px}.ask input{flex:1;min-width:0;padding:9px 11px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink)}
.apps label{display:flex;justify-content:space-between;gap:10px;padding:8px 0;border-bottom:1px solid var(--line);font:15px system-ui,sans-serif}
.empty{color:var(--soft);font-style:italic}a{color:inherit}
"""


def card(p, today):
    mine = p["direction"] == "mine"
    who = f"You → {html.escape(ledger.who(p))}" if mine else f"{html.escape(p['person'])} → you"
    due = p.get("due")
    if p["status"] == "kept":
        state = f"<span class=kept>Kept {html.escape(p.get('closed') or '')}</span>"
    elif p["status"] == "done":
        state = "<span class=kept>Done</span>"
    elif p["status"] == "dropped":
        state = "<span>Dropped</span>"
    elif due and due < today.isoformat():
        state = f"<span class=due>Late: was due {html.escape(due)}</span>"
    elif due == today.isoformat():
        state = "<span class=due>Due today</span>"
    else:
        state = f"<span>Due {html.escape(due) if due else 'no date given'}</span>"
    link = f"<a href='{html.escape(p['link'])}' target=_blank rel=noopener>where it was said</a>" if p.get("link") else ""
    actions = ""
    if p["status"] == "open":
        actions = (f"<form class=inline method=post action='/set'><input type=hidden name=id value='{p['id']}'>"
                   f"<button name=status value=done>{'I kept it' if mine else 'They kept it'}</button> "
                   f"<button name=status value=dropped>Drop</button></form>")
        d = remind.draft(p, today)
        actions += (f"<details><summary>{'Draft the message that keeps it' if mine else 'Draft a polite follow-up'}</summary>"
                    f"<pre>{html.escape(d)}</pre></details>")
    actions += cal_and_snooze(p)
    return (f"<div class=p><div class=who>{who}</div><div class=what>{html.escape(p['what'])}</div>"
            f"<q>{html.escape(p['quote'])}</q><div class=meta>{state}<span class=tag>{html.escape(p['source'] or '')}</span>"
            f"<span>said {html.escape(p['sent'])}</span>{link}</div>{actions}</div>")


def cal_and_snooze(p):
    """'Add to calendar' on a card with a date; snooze buttons on an open card. Same form style as /set."""
    pid = urllib.parse.quote(p["id"])
    out = ""
    if p["status"] == "open":
        out += (f"<form class=inline method=post action='/snooze'><input type=hidden name=id value='{html.escape(p['id'])}'>"
                f"<button name=to value=tomorrow>Snooze to tomorrow</button> "
                f"<button name=to value=monday>Snooze to Monday</button></form> ")
    if p.get("due"):
        out += f"<a href='/ics?id={pid}' download='promise-{html.escape(p['id'])}.ics'>Add to calendar</a>"
    return f"<div class=meta>{out}</div>" if out else ""


def section(title, ps, today):
    body = "".join(card(p, today) for p in ps) or "<p class=empty>Nothing here.</p>"
    return f"<h2>{title}</h2>{body}"


def page(query=""):
    today = dt.date.today()
    items = ledger.load()
    cfg = config.load()
    out = [f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
           f"<title>Promise Keeper</title><style>{CSS}</style><main><h1>Promise Keeper</h1>"
           f"<p class=sub>Promises you made, and promises made to you, caught from the apps you switch on.</p>"
           f"<form class=ask action='/'><input type=text name=q placeholder='What did I promise Ravi?' value='{html.escape(query)}'>"
           f"<button>Ask</button></form>"]
    if query:
        out.append(section(f"Answers for “{html.escape(query)}”", ledger.ask(items, query)[:6], today))
    due, late = ledger.due_on(items, today), ledger.late(items, today)
    out.append(section("Due today", due, today))
    out.append(section("Late", late, today))
    later = [p for p in items if p["status"] == "open" and p not in due and p not in late]
    later.sort(key=lambda p: p.get("due") or "9999")
    out.append(section("You promised", [p for p in later if p["direction"] == "mine"], today))
    out.append(section("Promised to you", [p for p in later if p["direction"] == "to_me"], today))
    closed = [p for p in items if p["status"] in ("kept", "done")][-6:]
    out.append(section("Kept", closed[::-1], today))
    out.append("<h2>Apps it may read</h2><form class=apps method=post action='/apps'>")
    for k, label in APPS.items():
        chk = "checked" if cfg["sources"].get(k) else ""
        out.append(f"<label>{label}<input type=checkbox name={k} {chk} onchange='this.form.submit()'></label>")
    out.append(f"<p class=sub>Switched-off apps are never opened. Last scan: {html.escape(cfg.get('last_scan') or 'never')}."
               f" <button formaction='/scan'>Scan now</button></p></form></main>")
    return "".join(out)


class H(BaseHTTPRequestHandler):
    def _ok(self):
        if not TOKEN:
            return True
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if q.get("t", [""])[0] == TOKEN or f"pk={TOKEN}" in (self.headers.get("Cookie") or ""):
            return True
        self.send_response(403)
        self.end_headers()
        self.wfile.write(b"Forbidden")
        return False

    def _send(self, body, code=200, extra=None):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if TOKEN:
            self.send_header("Set-Cookie", f"pk={TOKEN}; HttpOnly; SameSite=Strict; Secure; Path=/")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._ok():
            return
        u = urllib.parse.urlparse(self.path)
        if u.path == "/ics":
            return self._ics(urllib.parse.parse_qs(u.query).get("id", [""])[0])
        if u.path != "/":
            return self._send("Not found", 404)
        q = urllib.parse.parse_qs(u.query).get("q", [""])[0]
        self._send(page(q))

    def do_POST(self):
        if not self._ok():
            return
        n = int(self.headers.get("Content-Length") or 0)
        form = urllib.parse.parse_qs(self.rfile.read(n).decode())
        u = urllib.parse.urlparse(self.path).path
        if u == "/set":
            items = ledger.load()
            ledger.set_status(items, form.get("id", [""])[0], form.get("status", ["open"])[0])
            ledger.save(items)
        elif u == "/snooze":
            items = ledger.load()
            try:
                ledger.snooze(items, form.get("id", [""])[0], form.get("to", ["tomorrow"])[0])
            except ValueError:
                return self._send("Snooze to tomorrow or monday", 400)
            ledger.save(items)
        elif u == "/apps":
            cfg = config.load()
            for k in APPS:
                cfg["sources"][k] = k in form
            config.save(cfg)
        elif u == "/scan":
            agent.scan()
        self._send("", 303, {"Location": "/"})

    def _ics(self, pid):
        """GET /ics?id=<id>: one promise as a calendar file. GET /ics: every open promise with a date."""
        from . import ical
        items = ledger.load()
        if pid:
            p = next((x for x in items if x["id"] == pid and x.get("due")), None)
            if not p:
                return self._send("No promise with a date has that id", 404)
            body, name = ical.one(p), f"promise-{pid}.ics"
        else:
            body, name = ical.feed(items), "promises.ics"
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/calendar; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def serve(port=8080):
    print(f"Promise Keeper on http://0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
