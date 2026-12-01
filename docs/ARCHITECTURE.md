# Architecture

## 1. Recommended approach (summary)

The specification asks for a lot of moving parts. The approach that keeps it reliable and cheap is:

1. **One database is the source of truth.** PostgreSQL holds every topic, research file, script, scene, voiceover, video, upload, metric and agent execution. Agents never pass data to each other in memory; they read from and write to the database, so every hand-off is visible, logged and replayable.
2. **A small, explicit orchestrator instead of a framework.** Workflows are ordered stage lists (`app/orchestrator/pipelines.py`). A worker claims one stage at a time from PostgreSQL (`FOR UPDATE SKIP LOCKED`), runs the agent, records the result and queues the next stage. Retries, back-off, approval gates, QC rework loops and budget caps are ~300 lines of plain Python that are fully unit-tested.
3. **Agents are plain classes with one method.** `run(ctx) -> StageResult`. Inside an agent we can use whatever fits: a single LLM call (Ollama or Claude), a LangGraph sub-graph for multi-step reasoning, FFmpeg, Piper. The orchestrator does not care.
4. **Completely free by default (Tier 1).** Language model (Ollama), voice (Piper) and rendering (a built-in Pillow + FFmpeg renderer) all run on your own machine. Claude can be switched on per configuration later; budget caps default to $0 so nothing paid runs by accident.
5. **Human in the loop by default.** Ideas and videos need your approval; auto-publish is off until you switch it on.
6. **Honest status everywhere.** An agent that is not built, not configured or over budget says so; the dashboard never shows invented numbers.

## 2. System overview

```
                         ┌──────────────────────────────────────────────┐
                         │            React dashboard (Vite)            │
                         │ Dashboard · Trends · Studio · Calendar ·     │
                         │ Analytics · Marketing · Agents · Settings    │
                         └──────────────────────┬───────────────────────┘
                                                │ REST /api (JSON, polling)
┌──────────────────────┐        ┌───────────────▼────────────────┐
│  Services            │        │        FastAPI backend         │
│  Ollama (local LLM)  │        │  settings · runs · approvals   │
│  YouTube Data/OAuth/ │        │  content · analytics read APIs │
│   Analytics          │        └───────────────┬────────────────┘
│  Reddit · RSS ·      │                        │ SQLAlchemy
│  Wikipedia           │        ┌───────────────▼────────────────┐
└──────────▲───────────┘        │           PostgreSQL           │
           │                    │ domain tables + job queue +    │
           │                    │ execution logs + audit log     │
           │                    └───────────────▲────────────────┘
           │                                    │ claim / record
┌──────────┴────────────────────────────────────┴────────────────┐
│ Worker(s)  python -m app.worker                                 │
│  • heartbeat  • autopilot scheduler  • stale-job recovery       │
│  • engine: preflight → agent.run() → persist → next stage       │
│  Agents: trend · research · strategist · script · animation ·   │
│          voiceover · production · QC · SEO · marketing ·        │
│          publisher · analytics · improvement                    │
│  Local tools: Piper · FFmpeg · built-in renderer (Pillow)       │
└─────────────────────────────────────────────────────────────────┘
```

## 3. Components

| Component | Tech | Responsibility |
|---|---|---|
| Dashboard | React 18, TypeScript, Vite, Tailwind, Recharts | All operator views; polls the API every 3-15 s |
| API | FastAPI, SQLAlchemy 2, Pydantic | CRUD, approvals, settings validation, read models |
| Database | PostgreSQL 16, Alembic migrations | Domain data, queue, logs, audit |
| Worker | Python process (scale horizontally) | Executes pipeline stages, scheduler, recovery |
| Agents | Python classes in `app/orchestrator/registry.py` | Domain logic per stage |
| Media store | Local volume (`MEDIA_ROOT`) | Voiceovers, scene renders, final MP4s, thumbnails |

Redis is not needed in Phase 1: PostgreSQL queues a few hundred jobs per day with no strain. It can be added later behind the same engine interface if throughput ever requires it.

## 4. Workflows

| Pipeline | Trigger | Stages |
|---|---|---|
| `discovery` | Every 4-24 h (autopilot) or manual | trend_discovery → research → strategist |
| `production` | Per approved idea, up to the daily target | scriptwriter → animation_director → voiceover → video_production → quality_control → seo → marketing → **[approval gate]** → publishing |
| `analytics` | After publishing (24 h, 48 h, 7 d) | analytics → improvement |

Splitting discovery from production matters: discovery produces a ranked shortlist you can approve, and production only ever runs on approved ideas. See [AGENTS.md](AGENTS.md) for the stage lifecycle.

## 5. Data model and traceability

```
trending_topics ─┬─ research_records ── research_sources
                 └─ video_ideas ── scripts (versioned) ── storyboards ── animation_scenes
                                        └─ voiceovers
                    video_ideas ── videos ── publishing_records ── video_analytics
                                        └─ social_promotions
pipeline_runs ── agent_executions ── execution_logs        experiments
users ── channels      agents      system_settings      audit_logs      worker_heartbeats
```

- Every video links to its idea, which links to its topic and research record and sources, so `GET /api/videos/{id}` returns the full production history.
- Scripts are versioned; human edits create a new version (`edited_by_human = true`) and older versions stay.
- Every agent attempt is an `agent_executions` row with input, output, error, cost, duration and logs.
- Every human action (approve, reject, edit, settings change, agent toggle) is written to `audit_logs`.

## 6. Configuration

- **Secrets and infrastructure**: environment variables only (`.env`, see `.env.example`). Never stored in the DB, never returned by the API. The Settings page shows only whether each variable is set.
- **Operator behaviour** (daily target, duration, style, voice, schedule, auto-publish, discovery interval, QC threshold, retries, budget): `system_settings` table, validated against a typed schema in `app/settings_service.py`, edited from the dashboard.

## 7. Security notes

- All ports bind to `127.0.0.1`. Setting `DASHBOARD_PASSWORD` turns on a login for every API route (HMAC-signed, HttpOnly, SameSite=Lax session cookie; lockout after 5 failed attempts in 15 minutes). Even with it, don't expose the dashboard to the internet without HTTPS in front.
- YouTube OAuth tokens are stored encrypted (`channels.oauth_token_encrypted`, Fernet with a key derived from `SECRET_KEY`) and never returned by the API. The OAuth `state` is signed and expires after 10 minutes.
- Publishing always passes the approval gate unless auto-publish is on, including runs started directly at the publishing stage.
- The marketing agent drafts content only; it has no ability to post, vote, comment or follow.

## 8. Project structure

```
shorts-factory/
├── docker-compose.yml          # db + api + worker + web
├── .env.example                # every credential, with cost tier
├── docs/                       # this documentation
├── backend/
│   ├── alembic/                # migrations (0001_initial_schema)
│   ├── app/
│   │   ├── main.py             # FastAPI app
│   │   ├── config.py           # env settings
│   │   ├── models.py           # all tables
│   │   ├── settings_service.py # operator settings schema + validation
│   │   ├── integrations.py     # external services registry + honest status
│   │   ├── audit.py
│   │   ├── seed.py             # agents, owner, channel rows
│   │   ├── worker.py           # background worker loop
│   │   ├── api/                # system, orchestration, content, insights routes
│   │   └── orchestrator/
│   │       ├── base.py         # Agent contract, errors, StageResult
│   │       ├── registry.py     # the 12 agents + publisher
│   │       ├── pipelines.py    # workflow definitions
│   │       ├── engine.py       # claim / execute / retry / gate / rework
│   │       └── scheduler.py    # autopilot
│   └── tests/                  # engine + API tests (real PostgreSQL)
└── frontend/
    └── src/
        ├── api.ts              # typed client + polling hook
        ├── components/         # UI kit, run list
        └── pages/              # 8 pages + run inspector
```

## Assembly line (parallel lanes)

The worker runs one thread per lane slot instead of one stage at a time. Each lane pulls its own next job from the Postgres queue as soon as it is free, oldest run first, so several videos are in flight at different stages. Lanes and default caps (jobs at once): `llm` 1 (research, strategist, scriptwriter, animation director, SEO, marketing), `render` 1 (video production), `audio` 1 (voiceover), `light` 3 (trend discovery, QC, publishing, analytics, improvement). Override with `LANE_LLM_CONCURRENCY`, `LANE_RENDER_CONCURRENCY`, `LANE_AUDIO_CONCURRENCY`, `LANE_LIGHT_CONCURRENCY`. Keep `llm` and `render` at 1 on a 16 GB machine. Retries, the approval gate, rework loops and the API are unchanged. Tests refuse to run unless the database name contains "test".
