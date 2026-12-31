# Connectors

What Promise Keeper can do with each service once the owner connects it.

**None of these are connected yet, so none are tested live.** The code follows each provider's own docs and the request
examples the Sprites gateway publishes, and the tests run against copies of the documented replies. The first live call may
still show a difference.

- A tool is offered only while its connector is connected.
- **Reads** may run on their own. **Writes** run only after the owner approves that exact call.
- Keys stay in the gateway. They are never on the Sprite or in this code.
- Connect one at fly.io: Sprites, Connectors, New. Then give access to the `promise-keeper` Sprite.

Free tiers were read on 31 December 2026 from the linked pages. "Not stated" means we did not find it on the provider's site.

| Connector | Reads | Writes | Free tier | What the owner needs | Tested live |
|---|---|---|---|---|---|
| `agentmail` | `agentmail_inboxes`, `agentmail_search`, `agentmail_read_message`, `agentmail_read_thread` | `agentmail_send`, `agentmail_reply` | 3 inboxes, 3,000 emails a month ([pricing](https://www.agentmail.to/pricing)) | An API key and at least one inbox. A key for one inbox is enough. | no |
| `composio` | `gmail_search`, `gmail_read`, `calendar_events` | `gmail_send`, `gmail_reply`, `calendar_create` | 10,000 tool calls a month ([pricing](https://composio.dev/pricing)) | See "Gmail and Google Calendar" below. | no |
| `slack` | `slack_find`, `slack_read`, `slack_search` | `slack_post` (in the owner's name) | Slack has a free plan ([pricing](https://slack.com/pricing)) | Sign in with Slack. The default scopes are enough for public channels: `chat:write`, `channels:read`, `channels:history`, `users:read`, `team:read`, `search:read`. | no |
| `slack_bot` | `slack_bot_find`, `slack_bot_read` | `slack_bot_post` (in the bot's name) | Slack has a free plan ([pricing](https://slack.com/pricing)) | Sign in with Slack, then `/invite` the bot to each channel. Same scopes without `search:read`. | no |
| `notion` | `notion_search`, `notion_read` | `notion_create_page`, `notion_append` | Free plan ([pricing](https://www.notion.com/pricing)) | An internal connection token with read, insert and update content, and each page shared with it. | no |
| `calendly` | `calendly_event_types`, `calendly_meetings`, `calendly_invitees` | `calendly_link` (one booking only) | Free plan ([pricing](https://calendly.com/pricing)) | A personal access token with `users:read`, `event_types:read`, `scheduled_events:read`, `scheduling_links:write`. | no |
| `tavily` | `tavily_search` | | 1,000 credits a month, no card ([credits](https://docs.tavily.com/documentation/api-credits)) | An API key. | no |
| `exa` | `exa_search` | | $10 of credits a month and a $10 bonus, no payment method ([pricing](https://exa.ai/pricing)) | An API key. Connecting it runs one paid search. | no |
| `linkup` | `linkup_search` | | "Run 4,000 queries for free" ([pricing](https://www.linkup.so/pricing)) | An API key. | no |
| `firecrawl` | `firecrawl_read` | | 1,000 credits a month, no card ([pricing](https://www.firecrawl.dev/pricing)) | An API key. | no |
| `linear` | `linear_find` | `linear_create`, `linear_comment` | 2 teams, 250 issues ([pricing](https://linear.app/pricing)) | A personal API key with Read, Create issues and Create comments. | no |
| `asana` | `asana_find` | `asana_create`, `asana_comment` | Personal plan, 2 users ([pricing](https://asana.com/pricing)) | A personal access token. It has all of the owner's own permissions. `asana_workspace` if there is more than one workspace. | no |
| `discord` | | `discord_post` | Not stated | A bot token, and the bot in the server with View Channel and Send Messages. `discord_channel`. | no |
| `pushover` | | `pushover_notify` | 10,000 messages a month ([pricing](https://pushover.net/pricing)) | An application token, the Pushover app on the phone, and `pushover_user`. | no |
| `resend` | | `resend_send` | 100 emails a day, 3,000 a month ([limits](https://resend.com/docs/knowledge-base/account-quotas-and-limits)) | A key with Sending access, a verified domain, and `resend_from`. | no |
| `postmark` | | `postmark_send` | 100 emails a month ([pricing](https://postmarkapp.com/pricing)) | A Server API token, a verified sender, and `postmark_from`. | no |
| `nightmail` | | `nightmail_send` | 5,000 sent and 20,000 received a month ([pricing](https://nightmail.dev/pricing)) | A key with Send, a verified domain, and `nightmail_from`. | no |
| `tomorrow_io` | `weather_forecast` | | Not stated with a number | An API key that can list saved locations. | no |
| `deepgram` | `deepgram_transcribe` | `deepgram_speak` (saves an MP3 on the Sprite) | $200 of credit, no card ([pricing](https://deepgram.com/pricing)) | A project API key. Connecting it runs one short paid transcription. | no |
| `airtable` | `airtable_tables`, `airtable_find` | `airtable_add` | 1,000 API calls a month ([limits](https://support.airtable.com/docs/managing-api-call-limits-in-airtable)) | A personal access token with `schema.bases:read`, `data.records:read`, `data.records:write`, and only the bases it should reach. | no |
| `gitlab` | `gitlab_issue` | `gitlab_comment` | Free plan, no card ([pricing](https://about.gitlab.com/pricing/)) | Sign in with GitLab.com. Read-only reads issues; commenting needs read-write, which can also push code and merge. | no |
| `pinecone` | `pinecone_recall` | `pinecone_remember` | Starter plan ([pricing](https://www.pinecone.io/pricing/)) | An API key and one index, see below. | no |

## Settings

Values that are not secret go in `config.json` in `PK_HOME`. Add only the ones you use:

```json
{
  "composio_gmail_account": "ca_...",
  "composio_calendar_account": "ca_...",
  "asana_workspace": "1234567890",
  "discord_channel": "319674150115610528",
  "pushover_user": "your 30-character user key",
  "resend_from": "Ankith <me@example.com>",
  "postmark_from": "me@example.com",
  "nightmail_from": "me@example.com",
  "pinecone_index": "promise-keeper"
}
```

## Gmail and Google Calendar (Composio)

1. In the [Composio dashboard](https://dashboard.composio.dev), connect **Gmail** and **Google Calendar** with the owner's Google
   account. Composio's own Google sign-in app covers both. Give reading and sending for Gmail, and events for Calendar.
2. Copy the id of each connected account (it starts with `ca_`) into `composio_gmail_account` and `composio_calendar_account`.
3. Make a **project API key** that can find and run tools, and save it in the Composio connector at fly.io. A project created only
   for this keeps other connected apps out of reach: the key can use every account in its project.
4. If Composio answers that the account belongs to a different user, put the user id it was connected under in `composio_user_id`.

Composio reads and passes on the mail and events it is asked for. Sent mail goes out without the Gmail signature, so it is exactly
what was approved. A reply also quotes the last message, which Gmail readers expect. New events have no Meet link.

## The Pinecone index

Make it once, with a text field that Pinecone embeds by itself. The key is yours, so run this where you keep it, not on the Sprite:

```sh
curl -X POST https://api.pinecone.io/indexes \
  -H "Api-Key: $PINECONE_API_KEY" -H "Content-Type: application/json" -H "X-Pinecone-Api-Version: 2026-10" \
  -d '{"name": "promise-keeper", "schema": {"fields": {"chunk_text": {"type": "string", "embed": {}}}}}'
```

A new note takes a few seconds before it can be recalled.

## Choices worth knowing

- **`deepgram_speak` is a write.** The MP3 stays on the Sprite, in `PK_HOME/audio`, but the text goes to Deepgram and each call spends
  credit, so the owner says yes first.
- **`pinecone_remember` is a write.** The index is the owner's, but the note leaves the Sprite and stays until deleted.
- **`pushover_notify` is a write**, although it only reaches the owner.
- **Replies always name who gets them**, so the preview shows every recipient.
- **GitLab comments** cannot have a line starting with `/`, because GitLab would run it as a command.
- **Discord messages** never ping anyone, even with `@everyone` in the text.

## Not built

| Connector | Why |
|---|---|
| `jina_ai` | The page reader is on `r.jina.ai`. The Sprites connector forwards only `api.jina.ai` and says Reader and Search are not forwarded. Use `firecrawl_read`. |
| `elevenlabs` | The Sprites connector is for voice agents and says text to speech is refused. Use `deepgram_speak`. |
