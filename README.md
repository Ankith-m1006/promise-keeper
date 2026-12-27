# Promise Keeper

A personal agent on a Fly.io Sprite that catches the promises you make, and the ones made to you, in the apps you switch on. It keeps them in your own Box and reminds you on the day, with the message that keeps the promise already drafted.

- "I'll send you the deck by Monday" → **You → Ravi: send the deck**, due Mon 28 Dec.
- "We will pay invoice #114 by the 30th" → **Priya → you**, due 30 Dec. If it's late, you get a polite follow-up draft.
- A later "as promised, here is the deck" closes the first one as **kept** by itself.
- Ask "What did I promise Ravi?" and get the answer with the exact words and a link to where you said them.

## How it works

| Part | What it does |
|---|---|
| Sources (`pk/sources/`) | One adapter per app, each switched on or off. An app that is off is never opened. |
| `pk/extract.py` | Finds commitments ("I'll…", "we will…", "leave it with me…"), skips look-alikes ("let me know", "see you", quoted replies), and works out who and what. |
| `pk/dates.py` | Turns "by Friday", "tonight", "next week", "5 Jan", "by the 30th" into a date, counted from when the message was sent. |
| `pk/box.py` | Keeps the ledger in a `Promise Keeper` folder in your Box, with one note per promise holding the exact words as proof. |
| `pk/web.py` | The page on the Sprite's URL: due today, late, both directions, kept, ask, and the app switches. |

Every call to an app goes through the **Sprites connector gateway** (`http://sprite.internal/v1/gateway/...`). The keys never sit on the Sprite.

## Run

```
python3 -m pk on github      # switch an app on (gmail, github, sample)
python3 -m pk scan           # read new messages, catch promises
python3 -m pk morning        # today's list: due + late, with drafts
python3 -m pk ask "what does Priya owe me?"
python3 -m pk serve 8080     # the page
```

Offline demo with the sample inbox: `PK_FAKE=1 python3 -m pk on sample && PK_FAKE=1 python3 -m pk scan`.
Tests: `python3 -m unittest discover -s tests -t .`

Python 3.9+, standard library only.
