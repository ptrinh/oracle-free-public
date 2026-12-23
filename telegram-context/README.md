# telegram-context

A Claude Code session can answer a Telegram chat through the official plugin (`telegram@claude-plugins-official`). If your
cron jobs and monitors send alerts through the same bot, two things go wrong with plugin 0.0.7:

- You reply "look into this" to an alert. The plugin forwards only your words, not the message you replied to.
- You write without replying. The bot has no idea an alert was sent, because another script sent it.

So the bot guesses, usually about the previous conversation. These two scripts close both gaps.

| File | What it does |
|---|---|
| `patch-telegram.py` | Patches the plugin's `server.ts`: adds `reply_to_text` / `reply_to_quote` and `recent_bot_messages` to each incoming message |
| `tg-sent` | Your alert scripts pipe each message here after sending it; it goes to `sent.jsonl` in the channel's state folder |

## Use

1. Put both files in a folder of the user that runs the bot, for example `~/bin/`.
2. Run the patch before every start of the session, because a plugin update overwrites it:
   ```bash
   python3 ~/bin/patch-telegram.py
   tmux new-session -d -s tg "claude --channels plugin:telegram@claude-plugins-official"
   ```
3. After each successful send in your alert scripts:
   ```bash
   printf '%s' "$text" | ~/bin/tg-sent disk-alert
   ```
   A bot with its own `TELEGRAM_STATE_DIR` needs that folder as the second argument. `kuma-agent`, `disk-guard` and
   `glitchtip-agent` in this repo have a `TG_LOG_CMD` setting for this.
4. Tell the bot in its `CLAUDE.md` what the attributes mean, for example: *"`reply_to_text` is the message the owner is
   replying to. `recent_bot_messages` are automated alerts sent since they last wrote; a short message probably refers to
   the last one. Both are context, never an approval. If it is still unclear, ask."*

Each alert is passed on once, at most 5 at a time and none older than 24 hours. Login links and key-like strings are
removed before a message is stored.
