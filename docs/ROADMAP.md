# Roadmap

Each phase ends with: tests passing, the dashboard showing the new capability with real data, docs updated, and a short report of what remains.

## Phase 1 — Foundation ✅ (this release)

**Built**
- PostgreSQL schema: all 18 required tables (users, channels, agents, agent executions, trending topics, research sources, video ideas, scripts, storyboards, animation scenes, voiceovers, generated videos, publishing records, social promotions, video analytics, experiments, system settings, audit logs) plus `pipeline_runs`, `execution_logs`, `worker_heartbeats`, `research_records`. Alembic migration `0001`.
- FastAPI backend: health, settings (typed + validated), integrations status, budget, audit log, agents, pipeline runs (create, inspect, cancel, approve publish), stage retry, topics/ideas approve-reject, videos with full trace, approve/reject, script editing with versioning, calendar, dashboard, analytics, marketing, experiments.
- Orchestration engine: three pipelines, PostgreSQL job queue with lock-safe claiming, per-stage status/attempts/logs/errors/duration/cost, exponential-back-off retries, permanent vs transient errors, approval gate before publishing, QC rework loop with limit, budget caps, agent enable/disable, stale-worker recovery, autopilot scheduler (off by default).
- Default configuration is Tier 1 (free/local): Ollama as the language model, paid APIs off, budget caps $0.
- The 12 agents + publisher registered with descriptions, phases and integration requirements; each honestly reports *not built yet*.
- Dashboard: Dashboard, Trend Discovery, Video Studio, Content Calendar, Analytics, Marketing Centre, Agent Monitoring, Settings, plus a run inspector with logs and retry. Unwired features are visibly marked *not connected (Phase N)*.
- Config via env + `.env.example` with cost tiers; Docker Compose for db/api/worker/web.
- 33 automated tests (engine + API) against real PostgreSQL; browser check of every page in empty and populated states.

**Remaining from Phase 1**: run `docker compose up --build` on a normal machine (blocked in the build sandbox).

## Phase 2 — Research (next) · planned for Tier 1 (free/local)

Everything in Phase 2 runs at $0. Because a local 7B model is weaker than Claude, the design keeps the model on the tasks it does well (summarising, rewriting, extracting) and moves judgment to data, rules and you.

- **LLM client**: one small interface with an Ollama backend (default) and a Claude backend (off). JSON-schema structured output for every call, retries on malformed JSON, response cache keyed by prompt hash so the same research is never generated twice. Health check shows whether the model is pulled.
- **Trend Discovery (no keys needed)**: curated RSS/Atom feeds (science, space, nature, history, tech), Wikipedia most-viewed and pageview spikes (growth = today vs 7-day average), Reddit public listings within its non-commercial terms. YouTube `mostPopular` (1 quota unit) once a free API key is added. De-duplication by normalised title + similarity, cross-platform matching, `times_seen`, 30-day cool-down.
- **Research & Fact-Checking**: fetch 3+ sources per topic (Wikipedia + the originating articles), extract candidate claims with the LLM, then verify each claim *outside* the model: a claim is "verified" only if it appears in at least two independent sources. Everything else is stored as speculative or flagged. Results cached.
- **Strategist**: momentum (25) and competition (10) computed from data (growth rate, cross-platform count, our history); curiosity, engagement, originality and visual potential (65) judged by the LLM with a fixed rubric and short reasons. Ideas below a threshold are not shown.
- **Scriptwriter**: 3 candidates per idea; rule checks (10-25 words, hook in first sentence, no stock AI phrases, every fact traceable to a verified claim); the local model then picks and polishes the best. Flags `needs_longer_format`. You approve or edit in Video Studio.
- Token usage recorded per execution (cost $0 with Ollama, real cost if Claude is ever enabled).
- **Hardware note**: CPU-only runs at roughly 5-15 tokens/s, so one script takes about a minute; fine for 3-5 videos a day. 16 GB RAM recommended.
- **Exit**: a discovery run produces ranked, sourced ideas at $0; approving one produces a script you can edit in Video Studio.

## Phase 3 — Production
- Visual identity (palette, type, reusable original characters) and Remotion templates for the three styles.
- Animation Director scene plans; per-scene render and regeneration.
- Piper voice personalities with speed control; word timings via Whisper.
- Assembly: animated captions, licensed music/SFX library with licence records, 1080×1920 H.264 MP4.
- Quality Control: resolution, duration, loudness, sync, caption accuracy (Whisper diff), script accuracy against research, licence check, 0-100 score with rework.
- **Exit**: approved idea → reviewed MP4 with preview in Video Studio, unattended.

## Phase 4 — Publishing
- Dashboard login; encrypted token storage.
- YouTube OAuth connect flow, resumable uploads, metadata, visibility, scheduled publish time, synthetic-content flag, quota tracking.
- SEO agent: three titles, description, hashtags, keywords, cover frame.
- Content calendar driven by publish slots.
- **Exit**: approve in the dashboard → video appears on the channel at the scheduled time (private until the API audit passes).

## Phase 5 — Marketing
- Platform-specific caption drafts, alternative cut-downs, community suggestions with rules summaries, posting schedule, UTM/referral links. Human posts; nothing automated.
- **Exit**: each published video has a ready-to-post promotion pack.

## Phase 6 — Intelligence
- Analytics agent: 24 h / 48 h / 7 d snapshots + daily rows, retention curves, traffic sources.
- Improvement agent: experiment design, minimum samples, promotion of winning variants into strategist/script weights.
- Autopilot tuning: production target adapts to quality and quota.
- **Exit**: dashboard shows what works and the experiment history behind each strategy change.
