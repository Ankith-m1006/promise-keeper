# Promise Keeper

A personal agent on a Fly.io Sprite that catches the promises you make, and the ones made to you, in the apps you switch on. It keeps them on the Sprite and in your own Box (a "Promise Keeper" folder with one proof note per promise), through the **Sprites Box connector** and reminds you on the day, with the message that keeps the promise already drafted.

It reads GitHub through the **Sprites GitHub connector**, so no token ever sits on the Sprite. On its first real run it found that I had told 29 people "We'll open bounties soon" on my repo's bounty issues, and it showed that as one promise made to all 29.

- "I'll send you the deck by Monday" → **You → Ravi: send the deck**, due Mon 28 Dec.
- "We will pay invoice #114 by the 30th" → **Priya → you**, due 30 Dec. If it's late, you get a polite follow-up draft.
- A later "as promised, here is the deck" closes the first one as **kept** by itself.
- A promise made on a GitHub issue is closed as **kept** when your PR that fixes it is merged, or when you close the issue yourself as completed. The Kept card links to the PR or the issue as proof. Someone else closing the issue never counts.
- Ask "What did I promise Ravi?" and get the answer with the exact words and a link to where you said them.

## How it works

| Part | What it does |
|---|---|
| Sources (`pk/sources/`) | One adapter per app, each switched on or off. An app that is off is never opened. |
| `pk/extract.py` | Finds commitments ("I'll…", "we will…", "leave it with me…"), skips look-alikes ("let me know", "see you", quoted replies), and works out who and what. |
| `pk/agree.py` | Promises made by saying yes. "Meeting tomorrow at 2 pm, will you join?" then "Yes" becomes **join the meeting**, tomorrow, 2:00 pm. A no, a maybe, or "Can you hear me?" is not a promise. |
| `pk/dates.py` | Turns "by Friday", "tonight", "next week", "5 Jan", "by the 30th" into a date, counted from when the message was sent. Vague words like "soon" stay as words: it never makes up a date. |
| `pk/ledger.py` | The ledger on the Sprite. The same words said to many people are kept as one promise listing everyone. |
| `pk/github_kept.py` | During `scan`, checks each open GitHub promise you made (at most once every 6 hours): a merged PR of yours that says "fixes #N", "closes #N" or links the issue, or the issue closed by you as completed, marks it kept with that link. If in doubt, it stays open. |
| `pk/box.py` | Optional: copies the ledger to a `Promise Keeper` folder in your Box, with one note per promise holding the exact words as proof. |
| `pk/ical.py` | Add to calendar: a `.ics` file per promise with a date (all-day on the due day, the exact words and link in the notes, an alarm at 09:00), plus one feed of every open promise. |
| Snooze (`pk/ledger.py`) | Moves a due date to tomorrow or next Monday. The old date is kept, and the page says "snoozed to Mon 4 Jan". |
| `pk/stats.py` | The promise score ("You kept 7 of 9 promises (5 on time)", and how many others kept theirs) and the weekly recap. Only promises that came due or were closed are scored; a promise with no date counts as kept or not, never as on time or late; one promise made to many people counts once. |
| `pk/api.py`, `pk/users.py` | The Android app's JSON API (`/api/*`, Bearer token): a phone screen or shared text in, promises out. Each phone registers itself and gets its own private ledger. See below. |
| `pk/web.py` | The page on the Sprite's URL: a score strip ("Kept 7 of 9 · 5 on time"), due today, late, both directions, kept, ask, and the app switches. |

Every call to an app goes through the **Sprites connector gateway** (`http://sprite.internal/v1/gateway/...`). The keys never sit on the Sprite.

## Run

```
python3 -m pk on github      # switch an app on (gmail, github, sample)
python3 -m pk scan           # read new messages, catch promises
python3 -m pk morning        # today's list: due + late, with drafts, and your score
python3 -m pk recap         # the last 7 days: made, kept, still late, coming up, score
python3 -m pk recap --send  # the same, sent to your notify channels (once a day on GitHub)
python3 -m pk ask "what does Priya owe me?"
python3 -m pk ics [id]       # calendar file for one promise, or all open ones (page: /ics?id=<id>, /ics)
python3 -m pk snooze <id> tomorrow   # or monday
python3 -m pk serve 8080     # the page
python3 -m pk notify-test    # send one test reminder to each notify channel
python3 -m pk app-token      # the owner's API token for the app (--show prints it again)
python3 -m pk users          # the phones that registered (--delete <id> removes one)
```

## Android app API

A small JSON API so the Android app can send what is on the phone screen (or text shared to it) and get the promises back. Code: `pk/api.py` and `pk/users.py`, served by `python3 -m pk serve` next to the page.

There are two kinds of caller:

- **A phone that registered itself.** On first start the app calls `POST /api/register` (no token needed) and gets its own token and its own private account. Nothing to set up.
- **The owner.** The token made on the Sprite acts on the owner's own ledger, with Box and GitHub, exactly as before:

```
python3 -m pk app-token          # makes a new one (replaces any old one), saves it to config, prints it once
python3 -m pk app-token --show   # prints the current one
```

`PK_APP_TOKEN` in the environment wins over the saved one.

Every `/api/*` call except register sends `Authorization: Bearer <token>` (the page's `?t=` link and cookie do not open the API, and the API never sets the page cookie). A missing, wrong or deleted token gives `401 {"error": "..."}`. Bodies are JSON, at most 2 MB (`413` over), and bad JSON gives `400`. Every reply is `Content-Type: application/json; charset=utf-8`, errors as `{"error": "..."}`.

| Call | Body | Reply |
|---|---|---|
| `POST /api/register` (no auth) | `{"device": "android", "app_version": "1.1.0"}` | `201 {"token": "...", "user": "u_xxxxxxxxxxxx"}`. The token is shown only here. `429` after 10 new accounts from one network in an hour, `503` when the server has 500 accounts |
| `GET /api/me` | | `{"user": "u_..." or "owner", "created", "promises": n, "owner": true/false}` |
| `DELETE /api/me` | | `{"deleted": true}`: the account and all its promises are gone and the token stops working. `403` for the owner |
| `POST /api/capture` | `{"app": "com.whatsapp", "app_label": "WhatsApp", "width": 1080, "height": 2400, "captured_at": "2026-12-31T10:00:00+05:30", "blocks": [{"text", "left", "top", "right", "bottom"}]}` | `{"found": [promise], "new": n, "already_had": m, "kept": [promise]}` |
| `POST /api/text` | `{"text", "app", "app_label", "shared_at"}` | the same as capture |
| `GET /api/promises` | | `{"promises": [open ones, plus kept or done in the last 30 days], "today": "YYYY-MM-DD"}` |
| `POST /api/promises/<id>/status` | `{"status": "done" \| "dropped" \| "open"}` | `{"ok": true, "promise": promise}`, `404` for an unknown id |
| `POST /api/promises/<id>/snooze` | `{"to": "tomorrow" \| "monday"}` | the same |

A capture goes through `pk/screen.py` (screen blocks or shared text into messages), then the same catcher as every other app: find the promises, close any that this message keeps, add the new ones (the same words seen again are not added twice, so sending the same screen twice is safe), and save. For the owner it is also copied to Box when `"box"` is on; a Box failure never fails the call (the promise is already saved, and the reply carries `"box_error"`).

A promise in a reply: `id, direction ("mine" or "to_me"), person, who ("Ravi and 2 others"), what, quote, due (YYYY-MM-DD or null), due_words, status (open, kept, done, dropped), source ("screen" or "share"), subject, link, sent`, plus `app_label` and `closed`. On the page, a card caught on the phone shows the app's name (e.g. "WhatsApp") as its tag.

The limits can be changed in `config.json`: `"max_users": 500`, `"register_per_hour": 10`. The network is the first `X-Forwarded-For` address, or the connection's own address. To see or remove accounts on the Sprite:

```
python3 -m pk users                 # each account: id, created, last seen, how many promises (never tokens)
python3 -m pk users --delete <id>   # removes that account and its promises
```

### Privacy: each phone's data is separate

Each phone's promises live in their own folder, `~/.promise-keeper/users/<id>/promises.json` (owner-only, `0700`), and every call made with that phone's token reads and writes only that folder. A phone never sees another phone's promises or the owner's, and its captures are never sent to Box, GitHub or any other connector: those belong to the owner alone. The server keeps only a SHA-256 hash of each token (in `users.json`, `0600`), so a copy of that file cannot be used to sign in. Deleting the account in the app (`DELETE /api/me`) removes the folder and the hash at once.

## The daily list

The morning list is posted to a GitHub issue, using the same GitHub connector (no new key). Put this in `~/.promise-keeper/config.json`:

```
"notify": ["github"],
"github_inbox_repo": "Ankith-m1006/promise-keeper"
```

Promise Keeper keeps one open issue, **Promise Keeper: today's list**, in that repo (it opens it the first time, as you). Each morning it adds a comment with what is due today and what is late, with links. Nothing due or late means no comment, and it never comments twice on the same date. The comment is posted with your own GitHub account, and GitHub doesn't notify you about your own comments, so this is a daily log you check, not a push notification. For an alarm on your phone, use **Add to calendar** on any promise: the event rings at 09:00 on the due day. Run `python3 -m pk notify-test` once to check the comment lands. If `github_inbox_repo` is missing, that channel prints a clear error and the other channels still run.

`python3 -m pk recap --send` posts the weekly recap to the same channels. On GitHub it has its own once-a-day date (`github_recap_last`), so a recap and that day's morning list never block each other.

Offline demo with the sample inbox: `PK_FAKE=1 python3 -m pk on sample && PK_FAKE=1 python3 -m pk scan`.
Tests: `python3 -m unittest discover -s tests -t .`
Accuracy: `tests/test_eval.py` runs the catcher over 93 short GitHub-style comments in `tests/data/promises_eval.json` (44 real promises, 49 look-alikes: quotes, code blocks, negations, "if I get time…", "it will…", bots); it went from precision 0.77 / recall 0.84 to 1.00 / 1.00, and the test fails below 0.90 / 0.85.

Python 3.9+, standard library only.
