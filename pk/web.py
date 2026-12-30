"""The page on the Sprite's URL: today's promises, the open ones both ways, the app switches, and "ask"."""
import datetime as dt
import html
import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import agent, config, gateway, ledger, remind, stats

TOKEN = os.environ.get("PK_TOKEN", "")
# key: (label, how it reads, available on this Sprite)
APPS = {
    "github": ("GitHub comments", "Reads through the Sprites GitHub connector. No token sits on the Sprite.", True),
    "gmail": ("Gmail", "There is no Google connector in this Fly org, so Gmail cannot be read here.", False),
    "sample": ("Sample inbox (demo)", "Made-up messages for trying it out. Not real mail.", True),
}
CONNECTOR = {"github": "Sprites GitHub connector", "gmail": "Gmail", "sample": "sample inbox (demo)"}

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Geist+Mono:wght@400;500&display=swap');
/* Tokens taken from tryminmin.com's stylesheet: ink #1d1d1f, ink-60, paper #f7f8fa, sky/indigo/violet blues, cream and
   peach, hairline borders #1d1d1f17, ring #3d7cf2, 28px hairline grid, raised pill buttons (t-surface primary/outline),
   Inter with tight negative tracking, Geist Mono for small data. */
:root{--bg:#fff;--paper:#f7f8fa;--ink:#1d1d1f;--ink60:#1d1d1f99;--ink75:#1d1d1fbf;--border:#1d1d1f17;--muted:#f5f6f8;
--sky:#7cc4f6;--skysoft:#dcefff;--lav:#eaf5fe;--indigo:#2459d6;--violet:#3d7cf2;--cream:#fff8f1;--peach:#fde5d1;
--hair:#c9dcf6;--due:#c8161b;--duebg:#fdecec;--ok:#1d7a46;--okbg:#e7f6ee;--card:#fff;--grid:#1d1d1f0b;
--btn-top:#323137;--btn-bot:#201e25;--btn-edge:#4b4951;--btn-ring:#0d0d0d;--btn-ink:#fff;
--out-top:#fff;--out-bot:#f0f0f1;--out-ring:#00000026;
--sans:"Inter",ui-sans-serif,system-ui,-apple-system,"Helvetica Neue",sans-serif;--mono:"Geist Mono",ui-monospace,SFMono-Regular,Menlo,monospace;
--ease:cubic-bezier(.2,0,0,1)}
@media (prefers-color-scheme:dark){:root{--bg:#0f0f11;--paper:#141416;--ink:#f6f6f8;--ink60:#f6f6f899;--ink75:#f6f6f8bf;
--border:#ffffff17;--muted:#1b1b1e;--lav:#16213a;--skysoft:#1a2a45;--indigo:#8fb1e6;--violet:#7aa6ff;--cream:#22201c;--peach:#3a2a1e;
--hair:#2a3a5a;--due:#ff8a80;--duebg:#3a1517;--ok:#8fd19e;--okbg:#14301f;--card:#1b1b1e;--grid:#ffffff08;
--btn-top:#f6f6f8;--btn-bot:#dadadf;--btn-edge:#fff;--btn-ring:#b8b8bf;--btn-ink:#111113;
--out-top:#1b1b1e;--out-bot:#141416;--out-ring:#2e2e33}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;color:var(--ink);font:15px/1.45 var(--sans);letter-spacing:-.01em;overflow-wrap:anywhere;-webkit-font-smoothing:antialiased;
background-color:var(--paper);background-image:linear-gradient(var(--grid) 1px,transparent 1px),linear-gradient(90deg,var(--grid) 1px,transparent 1px);
background-size:28px 28px;background-position:50%}
main{max-width:720px;margin:0 auto;padding:40px max(16px,env(safe-area-inset-right)) 72px max(16px,env(safe-area-inset-left))}
header{padding-bottom:6px}
h1{font-size:clamp(34px,7vw,48px);line-height:1.02;font-weight:500;letter-spacing:-.045em;margin:0 0 12px;text-wrap:balance}
.lede{margin:0 0 16px;font-size:16px;line-height:1.45;color:var(--ink75);max-width:36em;text-wrap:pretty}
.status{font:12px/1.5 var(--mono);letter-spacing:0;color:var(--ink60);margin:0;display:flex;flex-wrap:wrap;gap:6px 8px}
.status span{background:var(--card);border-radius:99px;padding:4px 10px;box-shadow:0 0 0 1px var(--border)}
.status b{color:var(--ink);font-weight:500}
.sub.score,.score{display:inline-flex;align-items:center;gap:8px;margin:16px 0 0;font:500 13px var(--sans);color:var(--indigo);
background:var(--lav);border-radius:99px;padding:6px 14px;box-shadow:0 0 0 1px var(--hair)}
h2{font:500 21px/1.2 var(--sans);letter-spacing:-.03em;color:var(--ink);margin:36px 0 12px;display:flex;gap:10px;align-items:center}
h2 .n{font:500 12px var(--mono);letter-spacing:0;color:var(--ink60);background:var(--card);border-radius:99px;padding:2px 8px;box-shadow:0 0 0 1px var(--border)}
.p{background:var(--card);border-radius:18px;padding:18px 20px;margin:0 0 12px;
box-shadow:0 0 0 1px var(--border),0 1px 1px #0000000a,0 2px 4px #0000000d}
.who{font:500 13px/1.4 var(--sans);color:var(--ink60);letter-spacing:-.01em}
.what{font-size:19px;line-height:1.3;font-weight:500;letter-spacing:-.025em;margin:6px 0 10px}
.p q{display:block;color:var(--ink75);margin:0 0 12px;padding:10px 14px;background:var(--muted);border-radius:12px;font-size:14.5px}
.p q::before,.p q::after{content:none}
.meta{font:13px/1.4 var(--sans);color:var(--ink60);display:flex;gap:6px 12px;flex-wrap:wrap;align-items:center}
.due{color:var(--due);background:var(--duebg);border-radius:99px;padding:3px 10px;font-weight:500}
.kept{color:var(--ok);background:var(--okbg);border-radius:99px;padding:3px 10px;font-weight:500}
.tag{font:12px var(--mono);letter-spacing:0;background:var(--skysoft);color:var(--indigo);border-radius:99px;padding:3px 9px}
a{color:var(--indigo);text-decoration:underline;text-decoration-color:var(--hair);text-underline-offset:3px}
a:hover{text-decoration-color:var(--indigo)}
.meta a{display:inline-flex;align-items:center;min-height:44px}
button,input{font:500 14px var(--sans);letter-spacing:-.01em}
button{position:relative;min-height:44px;border:0;border-radius:99px;padding:0 18px;cursor:pointer;color:var(--ink);
background:linear-gradient(var(--out-top),var(--out-bot));box-shadow:0 0 0 1px var(--out-ring),0 1px 1px #0000000f,0 2px 4px #0000001a;
transition:scale .15s var(--ease),box-shadow .15s var(--ease)}
button:active{scale:.97}
button.main{color:var(--btn-ink);background:linear-gradient(var(--btn-top),var(--btn-bot));
box-shadow:0 0 0 1px var(--btn-ring),inset 0 1px 0 color-mix(in srgb,var(--btn-edge) 60%,transparent),0 2px 4px #0000001a}
:focus-visible{outline:none;box-shadow:0 0 0 3px color-mix(in srgb,var(--violet) 50%,transparent)!important;border-radius:12px}
button:focus-visible{border-radius:99px}
.actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
form.inline{display:inline-flex;flex-wrap:wrap;gap:8px}
details>summary{cursor:pointer;min-height:44px;display:flex;align-items:center;font:500 14px var(--sans);color:var(--indigo);list-style:none}
details>summary::-webkit-details-marker{display:none}
details>summary::before{content:'\\203A';flex:none;display:inline-block;width:1em;font-size:18px;transition:transform .2s var(--ease)}
details[open]>summary::before{transform:rotate(90deg)}
.draft{margin-top:4px}
pre{white-space:pre-wrap;background:var(--cream);box-shadow:0 0 0 1px var(--peach);padding:14px 16px;border-radius:12px;
font:13px/1.55 var(--mono);letter-spacing:0;margin:4px 0 0}
.people>summary{font:500 13px/1.4 var(--sans);color:var(--ink60)}.people>summary::before{content:none}
.people .more{color:var(--indigo);text-decoration:underline;text-decoration-color:var(--hair);text-underline-offset:3px}
.people .more::after{content:' \\25BE'}.people[open] .more::after{content:' \\25B4'}
.people ul{margin:2px 0 10px;padding:0;list-style:none;display:flex;flex-wrap:wrap;gap:6px;font:12px var(--mono);letter-spacing:0}
.people li{background:var(--muted);border-radius:99px;padding:4px 10px;box-shadow:0 0 0 1px var(--border)}
.ask{display:flex;gap:8px;margin-top:24px;padding:6px;background:var(--card);border-radius:99px;
box-shadow:0 0 0 1px var(--border),0 2px 4px #0000000d,0 8px 20px -8px #2459d633}
.ask input{flex:1;min-width:0;min-height:44px;padding:0 14px;border:0;background:transparent;color:var(--ink);font-weight:400;font-size:15px}
.ask input:focus-visible{box-shadow:none!important}
.ask:focus-within{box-shadow:0 0 0 1px var(--violet),0 0 0 4px color-mix(in srgb,var(--violet) 25%,transparent)}
.ask input::placeholder{color:var(--ink60)}
.clear{font:13px var(--sans);display:inline-flex;align-items:center;min-height:44px}
.apps{background:var(--card);border-radius:18px;padding:0 20px;margin:0;box-shadow:0 0 0 1px var(--border)}
.app{display:flex;justify-content:space-between;align-items:center;gap:14px;padding:12px 0;border-top:1px solid var(--border);min-height:64px}
.app:first-child{border-top:0}
.app .name{font:500 15px var(--sans);letter-spacing:-.015em;display:block}.app .how{font:13px/1.4 var(--sans);color:var(--ink60);display:block}
.app.off .name{color:var(--ink60)}
label.app{cursor:pointer}
.switch{appearance:none;-webkit-appearance:none;flex:none;width:46px;height:28px;border-radius:99px;background:#e4e5e9;
box-shadow:inset 0 0 0 1px #0000001a;position:relative;margin:6px 0;cursor:pointer;transition:background .2s var(--ease)}
.switch::after{content:'';position:absolute;top:3px;left:3px;width:22px;height:22px;border-radius:50%;background:#fff;
box-shadow:0 1px 2px #0000004d,0 0 0 1px #0000000d;transition:left .2s var(--ease)}
.switch:checked{background:linear-gradient(#2f6ff0,#3d7cf2)}.switch:checked::after{left:21px}
.na{flex:none;font:500 12px var(--mono);letter-spacing:0;color:var(--ink60);border:1px dashed var(--ink60);border-radius:99px;padding:4px 10px;text-align:center}
.note{font:13px/1.5 var(--sans);color:var(--ink60);margin:10px 0 0}
.scan{display:flex;flex-wrap:wrap;align-items:center;gap:10px 14px;margin-top:16px}
.scan .note{margin:0}
.empty{color:var(--ink60);margin:0 0 6px;padding:14px 18px;border-radius:14px;border:1px dashed var(--border);background:color-mix(in srgb,var(--card) 60%,transparent)}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
@media (max-width:480px){main{padding-top:28px}.what{font-size:18px}.p{padding:16px;border-radius:16px}.apps{padding:0 16px}
.actions button,form.inline button{flex:1 1 auto}}
"""


def people(p):
    """Everyone the promise went to. One name stays plain; many fold into a list you can open."""
    names = [p["person"]] + [n for n in (p.get("also") or []) if n != p["person"]]
    if len(names) == 1:
        return f"<div class=who>You → {html.escape(names[0])}</div>"
    rest = len(names) - 1
    items = "".join(f"<li>{html.escape(n)}</li>" for n in names)
    return (f"<details class=people><summary><span>You → {html.escape(names[0])} "
            f"<span class=more>and {rest} other{'s' if rest != 1 else ''}</span></span></summary>"
            f"<ul aria-label='All {len(names)} people this was promised to'>{items}</ul></details>")


def card(p, today):
    mine = p["direction"] == "mine"
    who = people(p) if mine else f"<div class=who>{html.escape(p['person'])} → you</div>"
    due = p.get("due")
    if p["status"] == "kept":
        state = f"<span class=kept>Kept {html.escape(p.get('closed') or '')}</span>"
        if (p.get("kept_by") or {}).get("link"):
            state += f"<a href='{html.escape(p['kept_by']['link'])}' target=_blank rel=noopener>{html.escape(p['kept_by'].get('why') or 'proof')}</a>"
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
        actions = (f"<form class=actions method=post action='/set'><input type=hidden name=id value='{html.escape(p['id'])}'>"
                   f"<button class=main name=status value=done>{'I kept it' if mine else 'They kept it'}</button>"
                   f"<button name=status value=dropped>Drop</button></form>")
        d = remind.draft(p, today)
        actions += (f"<details class=draft><summary>{'Draft the message that keeps it' if mine else 'Draft a polite follow-up'}"
                    f"</summary><pre>{html.escape(d)}</pre></details>")
    actions += cal_and_snooze(p)
    return (f"<article class=p>{who}<div class=what>{html.escape(p['what'])}</div>"
            f"<q>{html.escape(p['quote'])}</q><div class=meta>{state}<span class=tag>{html.escape(p['source'] or '')}</span>"
            f"<span>said {html.escape(p['sent'])}</span>{link}</div>{actions}</article>")


def section(title, ps, today, empty="Nothing here."):
    body = "".join(card(p, today) for p in ps) or f"<p class=empty>{empty}</p>"
    n = f"<span class=n>{len(ps)}</span>" if ps else ""
    return f"<section><h2>{title}{n}</h2>{body}</section>"


def status_line(cfg):
    """Last scan, the next one only if the settings say when, and which connector it reads through."""
    bits = [f"<span>Last scan: <b>{html.escape(cfg.get('last_scan') or 'never')}</b></span>"]
    nxt = cfg.get("next_scan") or cfg.get("schedule")
    if nxt:
        bits.append(f"<span>Next scan: <b>{html.escape(str(nxt))}</b></span>")
    on = [CONNECTOR[k] for k, (_, _, ok) in APPS.items() if ok and cfg["sources"].get(k)]
    via = ", ".join(on) or "no app switched on"
    if on and gateway.FAKE:
        via += " · offline test data"
    bits.append(f"<span>Reading: <b>{html.escape(via)}</b></span>")
    if cfg.get("box"):
        bits.append("<span>Copies to: <b>Box connector</b></span>")
    return f"<p class=status>{''.join(bits)}</p>"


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


def score_strip(items, today):
    """One line near the top: "Kept 7 of 9 · 5 on time · others kept 3 of 4". Empty until something is scored."""
    sc = stats.score(items, today)
    m, t = sc["mine"], sc["theirs"]
    bits = []
    if m["scored"]:
        bits.append(f"Kept {m['kept']} of {m['scored']}")
        if m["on_time"] or m["kept_late"]:
            bits.append(f"{m['on_time']} on time")
    if t["scored"]:
        bits.append(("others" if bits else "Others") + f" kept {t['kept']} of {t['scored']}")
    if not bits:
        return ""
    return f"<p class='sub score' title='{html.escape(sc['line'])}'>{' · '.join(bits)}</p>"




def page(query=""):
    today = dt.date.today()
    items = ledger.load()
    cfg = config.load()
    clear = "<a class=clear href='/'>Clear the question</a>" if query else ""
    out = [f"<!doctype html><html lang=en><meta charset=utf-8>"
           f"<meta name=viewport content='width=device-width,initial-scale=1,viewport-fit=cover'>"
           f"<meta name=color-scheme content='light dark'>"
           f"<title>Promise Keeper</title><style>{CSS}</style><main><header><h1>Promise Keeper</h1>"
           f"<p class=lede>It reads the apps you switch on, catches the promises you make and the ones made to you, "
           f"and reminds you on the day with the message already drafted.</p>{status_line(cfg)}</header>"
           f"<form class=ask action='/' role=search><input type=text name=q aria-label='Ask about a promise' "
           f"placeholder='What did I promise Ravi?' value='{html.escape(query)}'>"
           f"<button class=main>Ask</button></form>{clear}"]
    out.append(score_strip(items, today))
    if query:
        out.append(section(f"Answers for “{html.escape(query)}”", ledger.ask(items, query)[:6], today,
                           "No promise matches that."))
    due, late = ledger.due_on(items, today), ledger.late(items, today)
    out.append(section("Due today", due, today, "Nothing due today."))
    out.append(section("Late", late, today, "Nothing late."))
    later = [p for p in items if p["status"] == "open" and p not in due and p not in late]
    later.sort(key=lambda p: p.get("due") or "9999")
    out.append(section("You promised", [p for p in later if p["direction"] == "mine"], today,
                       "No open promises from you."))
    out.append(section("Promised to you", [p for p in later if p["direction"] == "to_me"], today,
                       "Nobody owes you anything right now."))
    closed = [p for p in items if p["status"] in ("kept", "done")][-6:]
    out.append(section("Kept", closed[::-1], today, "Nothing kept yet."))
    out.append("<section><h2>Apps it may read</h2><form class=apps method=post action='/apps'>")
    for k, (label, how, ok) in APPS.items():
        if not ok:
            out.append(f"<div class='app off' aria-disabled=true><span><span class=name>{label}</span>"
                       f"<span class=how>{how}</span></span><span class=na>Not available<br>on this Sprite</span></div>")
            continue
        chk = "checked" if cfg["sources"].get(k) else ""
        out.append(f"<label class=app><span><span class=name>{label}</span><span class=how>{how}</span></span>"
                   f"<input class=switch type=checkbox role=switch name={k} {chk} onchange='this.form.submit()'></label>")
    out.append("<noscript><p class=note><button>Save switches</button></p></noscript></form>"
               "<p class=note>An app that is switched off is never opened.</p>"
               "<form class=scan method=post action='/scan'><button class=main>Scan now</button>"
               f"<span class=note>Last scan: {html.escape(cfg.get('last_scan') or 'never')}</span></form>"
               "</section></main>")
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
            for k, (_, _, ok) in APPS.items():
                if ok:  # an app this Sprite can't reach is not a switch on the page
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
