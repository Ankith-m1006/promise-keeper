# Deploy on the Sprite (done 28 Dec)

- Sprite: `promise-keeper` (1 CPU, 1 GB, idle 5 min, label app:promise-keeper), URL https://promise-keeper-cak2u.sprites.app
- Code in /home/sprite/app (push: `fly sprites file push --parents --recursive -s promise-keeper pk tests fixtures README.md app/`)
- Service `http` on :8080 (`python3 -m pk serve 8080`), exposure: authenticated (Fly login only)
- Automations: `scan` hourly at :17 IST, `morning` 08:00 IST (scan + reminders). Log: /home/sprite/pk.log
- Connectors needed: Box (ledger + proof notes), GitHub (comments source). Grant them to this Sprite (label app:promise-keeper).
- No Google Workspace connector in this org's catalog, so Gmail is not available.
