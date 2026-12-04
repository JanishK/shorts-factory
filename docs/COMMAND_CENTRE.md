# Command Centre link

`ops/command_centre.py` links this factory to one business in the AI Business Command Centre (`JanishK/ai-command-centre`). On that business's page you see the factory's state and can use its main tools from your phone or any browser.

## What it does, every minute

1. Reads a summary from the local API: dashboard numbers, videos waiting for approval (title, length, QC score, description), proposed ideas, the last 15 runs, connected channels and uploads left today, 60 days of views, top videos, and recent watchdog alerts.
2. Sends it to the Command Centre over HTTPS with the sync token.
3. Runs any actions queued there and sends back each result.

The Mac always makes the call; the Command Centre never connects to it. Video files, file paths, keys and `.env` never leave the Mac: home-folder paths in error text are replaced with `~` and every field is length-capped. The token is only sent over `https://` (or to `localhost` for testing).

## Actions it will run

Only these, whatever the server sends: approve or reject a video waiting for approval, make a video from a proposed idea (approves it and starts production), reject an idea, retry a failed or blocked run, cancel a run, start a topic search, refresh YouTube stats. Each uses the same API the dashboard uses, so the approval gate, budgets and daily caps still apply. Approving publishing in the Command Centre needs an owner or admin there.

## Setup

1. In the Command Centre: open the business, click **Connect Shorts Factory**, copy the two lines.
2. Add them to `.env` here (`COMMAND_CENTRE_URL`, `COMMAND_CENTRE_TOKEN`).
3. `python3 ops/command_centre.py --once` to check (prints what happened), then `python3 ops/command_centre.py --install` to start it at login (launchd on a Mac, Startup folder on Windows).

Logs: `ops/command_centre.log`. Remove autostart on a Mac: `launchctl unload ~/Library/LaunchAgents/com.shortsfactory.commandcentre.plist`.

## When things go wrong

- **Page says "Mac offline"**: the Mac is asleep, off, or the script stopped. Check `ops/command_centre.log`.
- **"token rejected" in the log**: the token was replaced or unlinked. Click **New token** on the business page and update `.env`.
- **First sync slow**: the free Render server sleeps after 15 minutes; it takes up to a minute to wake. The script waits and retries.
- If a result can't be reported (server down), it is kept in `ops/command_centre_state.json` and sent next time.
