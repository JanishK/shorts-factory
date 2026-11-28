# Roadmap

Each phase ends with: tests passing, the dashboard showing the new capability with real data, docs updated, and a short report of what remains.

## Phase 1 — Foundation ✅ (this release)

**Built**
- PostgreSQL schema: all 18 required tables (users, channels, agents, agent executions, trending topics, research sources, video ideas, scripts, storyboards, animation scenes, voiceovers, generated videos, publishing records, social promotions, video analytics, experiments, system settings, audit logs) plus `pipeline_runs`, `execution_logs`, `worker_heartbeats`, `research_records`. Alembic migration `0001`.
- FastAPI backend: health, settings (typed + validated), integrations status, budget, audit log, agents, pipeline runs (create, inspect, cancel, approve publish), stage retry, topics/ideas approve-reject, videos with full trace, approve/reject, script editing with versioning, calendar, dashboard, analytics, marketing, experiments.
- Orchestration engine: three pipelines, PostgreSQL job queue with lock-safe claiming, per-stage status/attempts/logs/errors/duration/cost, exponential-back-off retries, permanent vs transient errors, approval gate before publishing, QC rework loop with limit, budget caps, agent enable/disable, stale-worker recovery, autopilot scheduler (off by default).
- The 12 agents + publisher registered with descriptions, phases and integration requirements; each honestly reports *not built yet*.
- Dashboard: Dashboard, Trend Discovery, Video Studio, Content Calendar, Analytics, Marketing Centre, Agent Monitoring, Settings, plus a run inspector with logs and retry. Unwired features are visibly marked *not connected (Phase N)*.
- Config via env + `.env.example` with cost tiers; Docker Compose for db/api/worker/web.
- 30 automated tests (engine + API) against real PostgreSQL; browser check of every page in empty and populated states.

**Remaining from Phase 1**: run `docker compose up --build` on a normal machine (blocked in the build sandbox).

## Phase 2 — Research (next)

- Trend Discovery: RSS/Atom feed set (science, tech, history, nature), Wikipedia pageview spikes, YouTube `mostPopular`, Reddit rising/top (when configured). De-duplication by normalised key + similarity, cross-platform matching, `times_seen`, cool-down so recent subjects aren't re-proposed.
- Research & Fact-Checking: fetch sources, Claude synthesis with citations, verified vs speculative claims, flags; research cache.
- Strategist: 0-100 scoring with the six weighted factors, saturation check against YouTube search counts and our own history, explanations.
- Scriptwriter: hook/fact/payoff, alt hook, scene breakdown, duration estimate, `needs_longer_format`.
- Per-agent model selection, token/cost accounting per execution, prompt caching.
- **Exit**: a discovery run produces ranked, sourced ideas; approving one produces a script you can edit in Video Studio.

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
