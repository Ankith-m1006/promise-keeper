# Deploy on the Sprite (done 28 Dec)

- Sprite: `promise-keeper` (1 CPU, 1 GB, idle 5 min, label app:promise-keeper), URL https://promise-keeper-cak2u.sprites.app
- Code in /home/sprite/app (push: `fly sprites file push --parents --recursive -s promise-keeper pk tests fixtures README.md app/`)
- Service `http` on :8080 (`python3 -m pk serve 8080`), exposure: authenticated (Fly login only)
- Automations: `scan` hourly at :17 IST, `morning` 08:00 IST (scan + reminders). Log: /home/sprite/pk.log
- Weekly recap (documented, not created yet): an automation every Sunday at 18:00 IST running `cd /home/sprite/app && python3 -m pk recap --send >> /home/sprite/pk.log 2>&1`. It sends the last 7 days (made, kept, still late, coming up, score) to the notify channels; on GitHub its once-a-day date is `github_recap_last`, separate from the morning's `github_inbox_last`.
- Connectors needed: Box (ledger + proof notes), GitHub (comments source). Grant them to this Sprite (label app:promise-keeper).
- No Google Workspace connector in this org's catalog, so Gmail is not available.
- Daily list: no Pushover/Discord connector here, so `morning` posts to a GitHub issue instead (a log, not a push: GitHub doesn't notify you of your own comments). On the Sprite, set in /home/sprite/.promise-keeper/config.json: `"notify": ["github"], "github_inbox_repo": "Ankith-m1006/promise-keeper"`, then run `python3 -m pk notify-test` once. Comments land on the open issue "Promise Keeper: today's list" (created on first send); the GitHub mobile app pushes them. The last sent date is kept in config.json as `github_inbox_last`.
