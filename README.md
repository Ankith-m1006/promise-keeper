# Promise Keeper

A personal agent on a Fly.io Sprite that catches the promises you make, and the ones made to you, in the apps you switch on. It keeps them on the Sprite (and in your Box, if you connect it) and reminds you on the day, with the message that keeps the promise already drafted.

It reads GitHub through the **Sprites GitHub connector**, so no token ever sits on the Sprite. On its first real run it found that I had told 29 people "We'll open bounties soon" on my repo's bounty issues, and it showed that as one promise made to all 29.

- "I'll send you the deck by Monday" → **You → Ravi: send the deck**, due Mon 28 Dec.
- "We will pay invoice #114 by the 30th" → **Priya → you**, due 30 Dec. If it's late, you get a polite follow-up draft.
- A later "as promised, here is the deck" closes the first one as **kept** by itself.
- Ask "What did I promise Ravi?" and get the answer with the exact words and a link to where you said them.

## How it works

| Part | What it does |
|---|---|
| Sources (`pk/sources/`) | One adapter per app, each switched on or off. An app that is off is never opened. |
| `pk/extract.py` | Finds commitments ("I'll…", "we will…", "leave it with me…"), skips look-alikes ("let me know", "see you", quoted replies), and works out who and what. |
| `pk/dates.py` | Turns "by Friday", "tonight", "next week", "5 Jan", "by the 30th" into a date, counted from when the message was sent. Vague words like "soon" stay as words: it never makes up a date. |
| `pk/ledger.py` | The ledger on the Sprite. The same words said to many people are kept as one promise listing everyone. |
| `pk/stats.py` | The promise score ("You kept 7 of 9 promises (5 on time)", and how many others kept theirs) and the weekly recap. Only promises that came due or were closed are scored; a promise with no date counts as kept or not, never as on time or late; one promise made to many people counts once. |
| `pk/box.py` | Optional: copies the ledger to a `Promise Keeper` folder in your Box, with one note per promise holding the exact words as proof. |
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
python3 -m pk serve 8080     # the page
python3 -m pk notify-test    # send one test reminder to each notify channel
```

## Reminders on your phone

The morning list can go to your phone through the **GitHub app**, using the same GitHub connector (no new key). Put this in `~/.promise-keeper/config.json`:

```
"notify": ["github"],
"github_inbox_repo": "Ankith-m1006/promise-keeper"
```

Promise Keeper keeps one open issue, **Promise Keeper: today's list**, in that repo (it opens it the first time, as you). Each morning it adds a comment with what is due today and what is late, with links. Nothing due or late means no comment, and it never comments twice on the same date. Install the GitHub app, sign in, and turn on push notifications: you are subscribed to the issue because you opened it. Run `python3 -m pk notify-test` once to check it arrives. If `github_inbox_repo` is missing, that channel prints a clear error and the other channels still run.

`python3 -m pk recap --send` posts the weekly recap to the same channels. On GitHub it has its own once-a-day date (`github_recap_last`), so a recap and that day's morning list never block each other.

Offline demo with the sample inbox: `PK_FAKE=1 python3 -m pk on sample && PK_FAKE=1 python3 -m pk scan`.
Tests: `python3 -m unittest discover -s tests -t .`

Python 3.9+, standard library only.
