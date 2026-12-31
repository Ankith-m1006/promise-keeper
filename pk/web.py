"""The page on the Sprite's URL: today's promises, the open ones both ways, the app switches, and "ask"."""
import datetime as dt
import html
import http.cookies
import hmac
import os
import urllib.parse
from pathlib import Path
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
@font-face{font-family:Inter;src:url(/fonts/inter.woff2) format("woff2");font-weight:100 900;font-display:swap}
@font-face{font-family:"Geist Mono";src:url(/fonts/geist-mono.woff2) format("woff2");font-weight:100 900;font-display:swap}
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
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%;scroll-padding-top:20px}
body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.5 var(--sans);letter-spacing:-.015em;overflow-wrap:anywhere;-webkit-font-smoothing:antialiased}
h1,h2,h3,p,ul,pre{margin:0}
svg{display:block;flex:none}
a,summary,button,input{font:500 14px/1.35 var(--sans);letter-spacing:-.015em;color:inherit}
a,summary,button,.app:not(.off){cursor:pointer}
a{display:inline-flex;align-items:center;gap:7px;min-height:44px;text-decoration:none;color:var(--indigo)}
a:hover,summary:hover,.more{text-decoration:underline;text-underline-offset:3px}
:focus-visible{outline:3px solid #3d7cf2;outline-offset:4px}
button,.pill{display:inline-flex;align-items:center;justify-content:center;gap:8px;border-radius:99px;min-height:44px;padding:8px 18px;
border:1px solid transparent;background:linear-gradient(var(--out-top),var(--out-bot)) padding-box,linear-gradient(var(--out-top),var(--out-ring)) border-box;
box-shadow:0 0 0 1px var(--out-ring),0 1px 1px #0000000f,0 2px 4px #0000001a;color:var(--ink)}
button.main{color:var(--btn-ink);background:linear-gradient(var(--btn-top),var(--btn-bot)) padding-box,linear-gradient(var(--btn-edge),var(--btn-bot)) border-box;
box-shadow:0 0 0 1px var(--btn-ring),inset 0 -3px 6px -3px #0002,0 2px 4px #0000001a}
button:hover,.pill:hover{filter:brightness(.95);text-decoration:none}
.wrap{width:min(1060px,92%);margin:auto}
nav,.brand,.tools,.score,.ask,.top,.who,.meta,.actions,.inline,.app,.jump,h2,.empty,summary{display:flex;align-items:center}
nav{height:76px;justify-content:space-between}
.brand{font-size:19px;letter-spacing:-.045em;font-weight:600;gap:9px;color:var(--ink)}
.brand svg{width:31px}
.tools{gap:12px}
header{background:var(--bg);border-bottom:1px solid var(--border)}
.overview{display:grid;grid-template-columns:1fr 1.15fr;gap:32px;align-items:center;padding:30px 34px;
background:linear-gradient(var(--grid) 1px,transparent 1px) center/28px 28px,linear-gradient(90deg,var(--grid) 1px,transparent 1px) center/28px 28px,
linear-gradient(110deg,var(--lav),var(--skysoft) 64%,var(--cream));border:1px solid var(--hair);border-radius:18px}
.eyebrow,.n,.tag,.date,.status,.score{font:12px/1.5 var(--mono);letter-spacing:-.025em}
.eyebrow{color:var(--indigo);display:flex;gap:7px;align-items:center}
h1{font-size:clamp(27px,3vw,34px);font-weight:500;line-height:1.12;letter-spacing:-.045em;margin-top:10px}
.ask{display:flex;gap:9px;padding:6px 7px 6px 16px;border-radius:99px;background:var(--card);color:var(--indigo);
box-shadow:0 0 0 1px var(--hair),0 2px 4px #0001,0 10px 20px -12px #2459d633}
.ask input{min-width:0;flex:1;min-height:44px;font-size:16px;color:var(--ink);font-weight:400;background:none;border:none}
.ask input::placeholder{color:var(--ink60)}
.ask:focus-within{outline:3px solid #3d7cf2;outline-offset:2px}
.ask input:focus{outline:none}
.score{margin:10px 0 0;gap:7px;color:var(--ink75);font:13px/1.55 var(--sans)}
.score svg{color:var(--indigo)}
main.wrap{padding:22px 0 80px}
.links{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin:14px 0 32px}
.jump{color:var(--ink);justify-content:center;gap:8px;padding:0 6px;border-radius:12px;background:var(--card);
box-shadow:0 0 0 1px var(--border),0 1px 2px #00000008}
.jump:hover,.jump:focus-visible{background:var(--lav);text-decoration:none}
.jump .n{font-size:12px;border-radius:8px;background:var(--muted);min-width:24px;text-align:center;padding:2px 5px}
.jump[href="#today"] .n{background:var(--skysoft);color:var(--indigo)}
.jump[href="#late"] .n{background:var(--duebg);color:var(--due)}
.jump[href="#kept"] .n{background:var(--okbg);color:var(--ok)}
.status{display:flex;gap:6px 20px;flex-wrap:wrap;margin:14px 0;color:var(--ink75)}
.status b{font-weight:400;color:var(--ink)}
h2{gap:9px;font-weight:500;letter-spacing:-.035em;font-size:22px;line-height:1.2;margin-bottom:14px}
h2 .n{color:var(--ink60)}
section{scroll-margin-top:10px}
section+section{margin-top:32px}
.board{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;align-items:start}
.apps,.p,.empty{border-radius:18px;background:var(--card);box-shadow:0 0 0 1px var(--border),0 1px 1px #00000008,0 3px 6px #00000006}
.empty{gap:10px;color:var(--ink75);padding:14px 18px;grid-column:1/-1;font-size:14px}
.empty svg{color:var(--indigo);background:var(--lav);border-radius:50%;width:28px;height:28px;padding:6px}
.p{padding:18px 20px}
.top,.actions,.inline,.meta{gap:8px 12px;flex-wrap:wrap}
.top{justify-content:space-between}
.who,summary{gap:9px;font-size:14px;font-weight:500}
.avatar{display:grid;place-items:center;flex:none;width:34px;height:34px;border-radius:50%;background:linear-gradient(135deg,var(--lav),var(--skysoft));color:var(--indigo);border:1px solid var(--hair)}
.incoming{background:var(--cream);border-color:var(--peach);color:var(--ink)}
.date{display:inline-flex;align-items:center;gap:6px;border-radius:20px;background:var(--lav);color:var(--indigo);padding:5px 10px}
.due{background:var(--duebg);color:var(--due)}.kept{background:var(--okbg);color:var(--ok)}
.what{font-size:18px;line-height:1.35;letter-spacing:-.024em;font-weight:500;margin:13px 0 8px}
q{display:block;font-size:14px;border-left:2px solid var(--sky);padding:3px 14px;color:var(--ink75)}
.meta{color:var(--ink75);font-size:13px;min-height:44px;margin-top:6px}
.tag{background:var(--muted);padding:3px 8px;border-radius:6px}
.meta a,.extras a{font-size:13px}
.buttons{display:flex;flex-wrap:wrap;gap:10px;border-top:1px solid var(--border);padding-top:15px;margin-top:6px}
.buttons button{font-size:13px;padding-inline:14px}
.actions,.inline{gap:10px;flex-wrap:wrap}
.inline button{color:var(--ink75);font-size:12px;padding-inline:12px}
.extras{display:flex;flex-wrap:wrap;gap:0 12px;justify-content:space-between;align-items:start;width:100%}
summary{min-height:44px;list-style:none;color:var(--indigo)}
summary::-webkit-details-marker{display:none}
.draft summary:after{content:"";width:6px;height:6px;border-bottom:1.5px solid;border-right:1.5px solid;transform:rotate(45deg)}
.draft[open]{width:100%}
.draft[open] summary:after{transform:rotate(225deg)}
pre{white-space:pre-wrap;font:13px/1.6 var(--mono);padding:16px;background:var(--cream);border:1px solid var(--peach);border-radius:12px}
.people summary{color:var(--ink)}
.more{color:var(--indigo)}
.people ul{display:flex;flex-wrap:wrap;gap:6px;list-style:none;padding:12px 0}
.people li{font:12px var(--mono);padding:6px 10px;border-radius:12px;background:var(--muted);max-width:100%}
#apps{margin-top:42px;padding-top:26px;border-top:1px solid var(--border)}
.apps{padding:0 20px}
.app{padding:14px 0;justify-content:space-between;gap:10px;flex-wrap:wrap}
.app+.app{border-top:1px solid var(--border)}
.app>span:first-child{flex:1;min-width:140px}
.name{font-weight:500}
.how,.note,.na{display:block;color:var(--ink75);font-size:13px;margin-top:4px}
.na{background:var(--cream);padding:6px 10px;border-radius:10px;border:1px solid var(--peach)}
.note{margin-top:12px}
.switch{appearance:none;-webkit-appearance:none;width:48px;height:44px;position:relative;cursor:pointer;margin:0}
.switch:before,.switch:after{position:absolute;content:"";border-radius:30px}
.switch:before{inset:8px 0;background:#9096a1;box-shadow:inset 0 1px 3px #0002}
.switch:after{top:11px;left:3px;width:22px;height:22px;background:white;box-shadow:0 1px 3px #0004}
.switch:checked:before{background:linear-gradient(#2459d6,#3d7cf2)}
.switch:checked:after{left:23px}
@media(max-width:960px){
 .overview{padding:24px;gap:18px}
 .jump{font-size:13px}
 .buttons button{padding-inline:12px}
}
@media(max-width:820px){
 .wrap{width:min(640px,92%)}
 .board,.overview{grid-template-columns:minmax(0,1fr)}
 .overview{padding:22px}
 .links{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 26px}
 .jump{flex:1 0 auto;padding-inline:11px;gap:6px}
 .inline button{font-size:13px}
}
@media(max-width:540px){
 nav{height:64px}
 .brand{font-size:17px;gap:5px}
 .brand svg{width:27px}
 .tools{gap:8px}
 .tools button,.pill{padding:6px 12px;font-size:13px}
 .tools svg,.ask button svg{display:none}
 main.wrap{padding:16px 0 52px}
 .overview{padding:17px 14px;gap:14px}
 h1{font-size:26px;margin-top:6px}
 .score{font-size:12px;margin-top:7px}
 .ask{padding:4px 5px 4px 12px;gap:6px}
 .ask input::placeholder{font-size:14px}
 .ask button{padding-inline:15px}
 .jump{font-size:13px;padding-inline:8px}
 .jump .n{min-width:20px;font-size:11px}
 .p{padding:16px}
 .top{gap:10px}
 .date{font-size:11px}
 .buttons form{width:100%}
 .buttons button{flex:1 1 auto}
 .draft summary{font-size:13px}
 .actions button{font-size:14px}
 .inline button{font-size:12px;padding-inline:8px}
 h2{font-size:20px;margin-bottom:12px}
 section+section{margin-top:24px}
 .board{gap:12px}
 .status{display:grid}
}
@media(max-width:369px){.brand{font-size:15px}.brand svg,.ask>svg{display:none}}
@media(prefers-reduced-motion:no-preference){
 html{scroll-behavior:smooth}
 button,.pill,.switch:after{transition:transform .15s var(--ease),left .15s var(--ease)}
 button:active,.pill:active{transform:scale(.97)}
}
"""


# Small line icons share the surrounding text colour.
ICONS = {
    "check": "M4 12l5 5L20 6",
    "scan": "M20 10a8 8 0 1 0-1 7M20 4v6h-6",
    "spark": "M10 4Q10 12 2 13Q10 14 10 22Q11 14 18 13Q11 12 10 4ZM19 2v6m-3-3h6",
    "calendar": "M4 5h16v16H4ZM8 3v4m8-4v4M4 10h16M8 15h3",
    "clock": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2",
    "apps": "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
    "arrow": "M3 12h17m-6-6 6 6-6 6",
    "draft": "M3 5h18v14H3zM3 6l9 7 9-7",
}


def icon(key, size=18):
    return (f"<svg aria-hidden=true width={size} height={size} viewBox='0 0 24 24' fill=none "
            f"stroke=currentColor stroke-width='1.8' stroke-linecap=round stroke-linejoin=round>"
            f"<path d='{ICONS[key]}'/></svg>")


MARK = """<svg aria-hidden="true" width="35" height="36" viewBox="0 0 36 36">
<rect x="2" y="2" width="32" height="32" rx="10" fill="#2459d6"/>
<path d="M7 18l8 9 14-17-14 10Z" fill="#7cc4f6"/>
<path d="M7 18l8 3 14-11-14 14Z" fill="white"/></svg>"""

def people(p):
    """Everyone the promise went to. One name stays plain; many fold into a list you can open."""
    names = [p["person"]] + [n for n in (p.get("also") or []) if n != p["person"]]
    avatar = f"<span aria-hidden=true class=avatar>{html.escape(names[0][:1].upper())}</span>"
    if len(names) == 1:
        return f"<div class=who>{avatar}You → {html.escape(names[0])}</div>"
    rest = len(names) - 1
    items = "".join(f"<li>{html.escape(n)}</li>" for n in names)
    return (f"<details class=people><summary>{avatar}<span>You → {html.escape(names[0])} "
            f"<span class=more>and {rest} other{'s' if rest != 1 else ''}</span></span></summary>"
            f"<ul aria-label='All {len(names)} people this was promised to'>{items}</ul></details>")


def card(p, today):
    mine = p["direction"] == "mine"
    if mine:
        who = people(p)
    else:
        initial = html.escape(p["person"][:1].upper())
        who = (f"<div class=who><span aria-hidden=true class='avatar incoming'>{initial}</span>"
               f"{html.escape(p['person'])} → you</div>")
    due = p.get("due")
    at = f", {html.escape(p['due_time'])}" if due and p.get("due_time") else ""
    if p["status"] == "kept":
        state = f"<span class='date kept'>{icon('check', 14)}Kept {html.escape(p.get('closed') or '')}</span>"
        if (p.get("kept_by") or {}).get("link"):
            state += f"<a href='{html.escape(p['kept_by']['link'])}' target=_blank rel=noopener>{html.escape(p['kept_by'].get('why') or 'proof')}</a>"
    elif p["status"] == "done":
        state = f"<span class='date kept'>{icon('check', 14)}Done</span>"
    elif p["status"] == "dropped":
        state = "<span>Dropped</span>"
    elif due and due < today.isoformat():
        state = f"<span class='date due'>{icon('clock', 14)}Late: was due {html.escape(due)}{at}</span>"
    elif due == today.isoformat():
        state = f"<span class='date due'>{icon('clock', 14)}Due today{at}</span>"
    else:
        state = f"<span class=date>{icon('calendar', 14)}Due {html.escape(due) if due else 'no date given'}{at}</span>"
    link = f"<a href='{html.escape(p['link'])}' target=_blank rel=noopener>where it was said</a>" if p.get("link") else ""
    # caught on the phone (a screen capture or a share): the tag names the app it was in, e.g. "WhatsApp"
    tag = p.get("app_label") if p.get("source") in ("screen", "share") and p.get("app_label") else p.get("source")
    actions = ""
    if p["status"] == "open":
        actions = (f"<form class=actions method=post action='/set'><input type=hidden name=id value='{html.escape(p['id'])}'>"
                   f"<button class=main name=status value=done>{icon('check')}{'I kept it' if mine else 'They kept it'}</button>"
                   f"<button name=status value=dropped>Drop</button></form>")
        d = remind.draft(p, today)
        draft = (f"<details class=draft><summary>{icon('draft')}"
                 f"{'Draft the message that keeps it' if mine else 'Draft a polite follow-up'}"
                 f"</summary><pre>{html.escape(d)}</pre></details>")
    else:
        draft = ""
    controls = actions + cal_and_snooze(p, draft)
    if controls:
        controls = f"<div class=buttons>{controls}</div>"
    return (f"<article class=p><div class=top>{who}{state}</div>"
            f"<h3 class=what>{html.escape(p['what'])}</h3>"
            f"<q>{html.escape(p['quote'])}</q><div class=meta><span class=tag>{html.escape(tag or '')}</span>"
            f"<span>said {html.escape(p['sent'])}</span>{link}</div>{controls}</article>")


def section(title, ps, today, empty="Nothing here.", anchor=""):
    body = "".join(card(p, today) for p in ps) or f"<p class=empty>{icon('check')}{empty}</p>"
    n = f"<span class=n>{len(ps)}</span>" if ps else ""
    attr = f" id='{html.escape(anchor)}'" if anchor else ""
    return f"<section{attr}><h2><span>{title}</span>{n}</h2><div class=board>{body}</div></section>"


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


def cal_and_snooze(p, draft=""):
    """'Add to calendar' on a card with a date; snooze buttons on an open card. Same form style as /set."""
    pid = urllib.parse.quote(p["id"])
    out = ""
    if p["status"] == "open":
        out += (f"<form class=inline method=post action='/snooze'><input type=hidden name=id value='{html.escape(p['id'])}'>"
                f"<button name=to value=tomorrow>Snooze to tomorrow</button> "
                f"<button name=to value=monday>Snooze to Monday</button></form> ")
    extras = draft
    if p.get("due"):
        extras += f"<a href='/ics?id={pid}' download='promise-{html.escape(p['id'])}.ics'>{icon('calendar', 16)}Add to calendar</a>"
    return out + (f"<div class=extras>{extras}</div>" if extras else "")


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
    return f"<p class='sub score' title='{html.escape(sc['line'])}'>{icon('check')}{' · '.join(bits)}</p>"


def page(query=""):
    today = dt.date.today()
    items = ledger.load()
    cfg = config.load()
    due, late = ledger.due_on(items, today), ledger.late(items, today)
    later = [p for p in items if p["status"] == "open" and p not in due and p not in late]
    later.sort(key=lambda p: p.get("due") or "9999")
    closed = [p for p in items if p["status"] in ("kept", "done")][-6:]
    groups = [
        ("today", "Due today", due, "Nothing due today."),
        ("late", "Late", late, "Nothing late."),
        ("mine", "You promised", [p for p in later if p["direction"] == "mine"],
         "No open promises from you."),
        ("theirs", "Promised to you", [p for p in later if p["direction"] == "to_me"],
         "Nobody owes you anything right now."),
        ("kept", "Kept", closed[::-1], "Nothing kept yet."),
    ]
    open_count = len(due) + len(late) + len(later)
    headline = f"{open_count} open promise{'s' if open_count != 1 else ''}"
    links = "".join(f"<a class=jump href='#{key}'>{title}<span class=n>{len(rows)}</span></a>"
                    for key, title, rows, _ in groups)
    clear = "<a class=clear href='/'>Clear the question</a>" if query else ""
    out = [f"""<!doctype html><html lang=en><meta charset=utf-8>
        <meta name=viewport content='width=device-width,initial-scale=1,viewport-fit=cover'>
        <meta name=color-scheme content='light dark'>
        <title>Promise Keeper</title><style>{CSS}</style><body>
        <header><nav class=wrap aria-label='Main'>
          <a class=brand href='/'>{MARK}Promise Keeper</a>
          <div class=tools><a class=pill href='#apps'>{icon('apps', 16)}Apps</a>
          <form method=post action='/scan'><button class=main>{icon('scan')}Scan now</button></form></div>
        </nav></header>
        <main class=wrap>
          <div class=overview>
            <div>
              <p class=eyebrow>{icon('calendar', 16)}{today.strftime('%A, %B')} {today.day}</p>
              <h1>{headline}</h1>{score_strip(items, today)}
            </div>
            <div>
              <form class=ask action='/' role=search>{icon('spark', 20)}
                <input type=text name=q aria-label='Ask about a promise'
                 placeholder='What did I promise Ravi?' value='{html.escape(query)}'>
                <button class=main>Ask{icon('arrow')}</button>
              </form>{clear}
            </div>
          </div>
          <div class=links role=navigation aria-label='Promise sections'>{links}</div>"""]
    if query:
        out.append(section(f"Answers for “{html.escape(query)}”", ledger.ask(items, query)[:6], today,
                           "No promise matches that."))
    for key, title, rows, empty in groups:
        out.append(section(title, rows, today, empty, key))
    out.append(f"<section id=apps><h2>Apps it may read</h2>{status_line(cfg)}"
               "<form class=apps method=post action='/apps'>")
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
               "</section></main></body></html>")
    return "".join(out)


class H(BaseHTTPRequestHandler):
    def _ok(self):
        if not TOKEN:
            # behind Fly's own sign-in this is fine; on a public address, refuse rather than open the page
            if os.environ.get("PK_PUBLIC") == "1":
                self.send_response(403)
                self.end_headers()
                self.wfile.write(b"Forbidden: set PK_TOKEN")
                return False
            return True
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        cookie = http.cookies.SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie") or "")
        except http.cookies.CookieError:
            pass
        given = [q.get("t", [""])[0], cookie["pk"].value if "pk" in cookie else ""]
        if any(g and hmac.compare_digest(g, TOKEN) for g in given):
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

    def _api(self):
        """/api/* is the Android app's: it uses its own Bearer token, not the page's ?t= or cookie."""
        path = urllib.parse.urlparse(self.path).path
        return path == "/api" or path.startswith("/api/")

    def do_GET(self):
        if self._api():
            from . import api
            return api.handle(self, "GET")
        if not self._ok():
            return
        u = urllib.parse.urlparse(self.path)
        if u.path in ("/fonts/inter.woff2", "/fonts/geist-mono.woff2"):
            data = (Path(__file__).parent / u.path[1:]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "font/woff2")
            self.send_header("Cache-Control", "private, max-age=86400")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if u.path == "/ics":
            return self._ics(urllib.parse.parse_qs(u.query).get("id", [""])[0])
        if u.path != "/":
            return self._send("Not found", 404)
        q = urllib.parse.parse_qs(u.query).get("q", [""])[0]
        self._send(page(q))

    def do_POST(self):
        if self._api():
            from . import api
            return api.handle(self, "POST")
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

    def do_DELETE(self):
        if self._api():  # DELETE /api/me: a phone removes its own account
            from . import api
            return api.handle(self, "DELETE")
        self.send_error(501, "Unsupported method ('DELETE')")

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
