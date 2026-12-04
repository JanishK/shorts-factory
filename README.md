# Shorts Factory

An autonomous, multi-agent production system for original animated YouTube Shorts: it discovers trending subjects, researches and fact-checks them, writes scripts, animates, narrates, renders, quality-checks, publishes (with your approval) and learns from analytics.

**Cost setup: Tier 1, completely free/local** (Ollama, Piper, FFmpeg and a built-in renderer on your machine; paid APIs off, budget caps $0). Upgrade later is configuration only; see [docs/COSTS.md](docs/COSTS.md).

**Status: all 6 phases complete.** From trend to your channel and back: discovery, research, scoring, script, storyboard, voice, render, quality control, SEO metadata, promotion drafts for you to post, approval-gated YouTube upload at your publish slots, private analytics, and experiments that learn which styles, voices and topics hold viewers, all free on your machine. See [docs/ROADMAP.md](docs/ROADMAP.md).

## Documentation

| Doc | What's in it |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Approach, components, workflows, data model, project structure |
| [Agents](docs/AGENTS.md) | How agents communicate, stage lifecycle, retries, approval gate, the 12 agents |
| [API requirements](docs/API_REQUIREMENTS.md) | Every external service, free / free tier / paid, quotas, setup steps |
| [Costs](docs/COSTS.md) | Free/local, mostly-free and advanced setups with estimates |
| [Limitations](docs/LIMITATIONS.md) | Platform, content and technical risks with mitigations |
| [Roadmap](docs/ROADMAP.md) | Phases 1-6, what's done, what's next |
| [Low usage](docs/LOW_USAGE.md) | How ongoing production avoids paid calls and wasted compute |
| [Remote access & Mac](docs/REMOTE_ACCESS.md) | Free Cloudflare Tunnel for phone access, running on macOS |
| [Decisions](docs/DECISIONS.md) | Why things are built the way they are |
| [Command Centre link](docs/COMMAND_CENTRE.md) | Show and run the factory from a business page in your AI Business Command Centre |

## Quick start (Docker)

Windows, Mac or Linux, one command: `python scripts/setup.py` (checks Docker, writes `.env`, starts everything).
Manual steps:

```bash
cp .env.example .env          # no keys required
# after `docker compose up`, once:
# docker compose exec ollama ollama pull qwen2.5:7b
# docker compose exec worker python -m app.media.download_voices
docker compose up --build
docker compose exec ollama ollama pull qwen2.5:7b   # once, ~4.7 GB (used from Phase 2)
```

Open http://localhost:8080. API docs: http://localhost:8000/docs.

Try it: click **Run trend discovery** on the Dashboard, then open the run from Agent Monitoring. You'll see the engine claim the first stage and block it with the reason (*planned for Phase 2*), with logs and a retry button.

## Running without Docker

Requirements: Python 3.12+, Node 20+, PostgreSQL 16.

```bash
# database
createdb shorts
export DATABASE_URL=postgresql+psycopg://<user>@localhost:5432/shorts

# backend
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head && python -m app.seed
uvicorn app.main:app --reload          # API on :8000
python -m app.worker                   # in a second terminal

# frontend
cd frontend
npm install
npm run dev                            # dashboard on :5173 (proxies /api to :8000)
```

## Tests

```bash
cd backend
createdb shorts_test
DATABASE_URL=postgresql+psycopg://<user>@localhost:5432/shorts_test pytest
cd ../frontend && npm run build        # type-check + production build
```

86 tests cover marketing drafts and community rules, login and token encryption, the YouTube connect and upload flow (against a mock of Google's API), SEO rules, the approval gate, the Phase 3 production line (a full render through QC with real FFmpeg, scene caching, per-scene re-render, QC rework limits, rule-based fallback), the Phase 2 agents (source merging, fact verification outside the model, scoring, script rules, caching and usage caps) and the orchestration engine (success path, approval gate, auto-publish, retries with back-off, retry exhaustion, permanent errors, unexpected exceptions, honest blocking, missing integrations, manual retry, disabled agents, QC rework limit, budget cap, cancellation, concurrent workers, stale-worker recovery, autopilot) and the API. See [docs/LOW_USAGE.md](docs/LOW_USAGE.md) for how ongoing production keeps usage low.

## Safety rules built in

- Approval required before publishing; auto-publish is an explicit setting.
- No fabricated metrics: analytics only from the YouTube Analytics API.
- No engagement automation: the marketing agent drafts, you post.
- Paid API spend capped per day and per month ($0 by default: Tier 1).
- Credentials only in environment variables; never stored in the database or shown in the UI.
- Do not expose this to the internet: it has no login yet (Phase 4).

## Linking to the Command Centre

`python3 ops/command_centre.py --install` (after adding `COMMAND_CENTRE_URL` and `COMMAND_CENTRE_TOKEN` to `.env`) sends a short status to your AI Business Command Centre every minute and runs what you click on the business page there: approve or reject videos, make a video from an idea, find topics, retry or cancel runs, refresh stats. The Mac makes every call, so nothing is exposed. See [docs/COMMAND_CENTRE.md](docs/COMMAND_CENTRE.md).

## Running unattended (Windows)

`python ops\watchdog.py --install` once, then log out and back in (or run `python ops\watchdog.py` now). Every 5 minutes it restarts Docker or broken containers, keeps up to 4 videos waiting for your approval (it never approves publishing), refreshes YouTube stats hourly, and tries a run again every 12 hours when a YouTube or paid-API limit stopped it. It writes a summary to `ops/status.md` and a log to `ops/watchdog.log`. Set `WATCHDOG_TARGET` to change the 4.

`python ops\agents.py` runs or inspects any agent (`list`, `status`, `errors`, `discover`, `produce`, `analytics`, `run ID`, `retry ID`). Problems pop up as a Windows notification and are listed in `ops/alerts.md`.
