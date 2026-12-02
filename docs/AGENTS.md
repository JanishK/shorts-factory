# Agents and how they communicate

## Principle: agents talk through the database, coordinated by the engine

Agents never call each other. Each pipeline stage is one `agent_executions` row. The engine:

1. **claims** the next runnable stage (`pending`, or `retrying` whose back-off has elapsed) with `SELECT … FOR UPDATE SKIP LOCKED`, so any number of workers can run safely;
2. runs a **preflight**: is the agent enabled, implemented, are its integrations ready, is there budget left;
3. calls `agent.run(ctx)`. The context gives the agent a DB session, the run, the stage, current settings, a logger, and `ctx.upstream` (outputs of earlier stages in the same run). Agents also read and write domain tables (topics, scripts, scenes, …);
4. **persists** the `StageResult` (output JSON, cost), appends logs, then queues the next stage, pauses at the approval gate, or sends the run back for rework.

Because everything goes through rows, the dashboard can show exactly what each agent is doing, and a crashed worker loses nothing: its stage is re-queued by heartbeat recovery.

## The agent contract (`app/orchestrator/base.py`)

```python
class MyAgent(BaseAgent):
    key = "scriptwriter"
    name = "Scriptwriter"
    phase = 2
    implemented = True
    requires = ("llm",)          # integration keys that must be "ready"; "llm" = configured provider
    uses_llm = True              # paid (and budget-capped) only when LLM_PROVIDER=claude

    def run(self, ctx: StageContext) -> StageResult:
        idea = ctx.db.get(VideoIdea, ctx.run.video_idea_id)
        ctx.log("info", f"Writing script for idea {idea.id}")
        ...
        return StageResult(output={"script_id": script.id}, cost_usd=Decimal("0.012"))
```

Errors an agent can raise:

| Exception | Engine behaviour |
|---|---|
| `TransientError` (or any unexpected exception) | Retry with exponential back-off (15 s, 30 s, 60 s … max 15 min) up to `max_stage_attempts`, then fail the run |
| `PermanentError` | Fail the stage and run immediately, no retry |
| `NotImplementedYet` | Block the run with status `not_implemented` |

All database changes an agent made during a failed attempt are rolled back, so a retry starts clean.

## Stage statuses

| Status | Meaning | Run status |
|---|---|---|
| `waiting` | earlier stages not done | — |
| `pending` | ready to be claimed | running |
| `running` | a worker is on it | running |
| `retrying` | failed transiently; next attempt scheduled | running |
| `succeeded` | done | next stage / succeeded |
| `failed` | out of retries or permanent error | **failed** (later stages cancelled) |
| `not_implemented` / `not_connected` / `disabled` / `budget_exceeded` | cannot run, with the reason recorded | **blocked** (manual *Retry stage* resumes it) |
| `cancelled` | run cancelled | cancelled |

A blocked preflight does not consume an attempt.

## Control points

- **Approval gate.** Before `publishing`, a production run moves to `awaiting_approval` unless *auto-publish* is on. Approving the video (Video Studio) or the run (run inspector) releases it.
- **QC rework loop.** Quality Control can return `StageResult(rework_stage="video_production", rework_reason=...)`. The engine re-queues that stage and every stage after it, up to 2 correction loops; a third rejection fails the run with the reasons attached.
- **Budget cap.** Stages that would spend money (any paid API, or the LLM when `LLM_PROVIDER=claude`) are blocked when today's or this month's recorded spend reaches the cap. Caps default to $0 (Tier 1).
- **Agent switch.** Any agent can be disabled from Agent Monitoring; runs that reach it block with `disabled`.
- **Autopilot** (`scheduler.py`, off by default) starts a discovery run every *N* hours if none is active, and production runs for the best-scored approved ideas until the daily target is met.

## The 12 agents

| # | Agent | Phase | Needs (LLM = Ollama by default) | Paid API (only if Claude chosen) | Reads → writes |
|---|---|---|---|---|---|
| 1 | Trend Discovery | 2 | RSS/Wikipedia (free); YouTube, Reddit when configured | no | sources → `trending_topics` (de-duplicated by `dedupe_key`, `times_seen` incremented) |
| 2 | Research & Fact-Checking | 2 | LLM | yes | topic → `research_records`, `research_sources` (verified vs speculative, flags) |
| 3 | Viral Content Strategist | 2 | LLM | yes | researched topics + past performance → `video_ideas` with 0-100 score breakdown and rationale |
| 4 | Scriptwriter | 2 | LLM | yes | idea + research → `scripts` (hook, alt hook, body, payoff, voiceover text, scenes, duration; flags `needs_longer_format`) |
| 5 | Animation Director | 3 | LLM (rule-based fallback at the usage cap) | yes | script → `storyboards`, `animation_scenes` (template, on-screen text, icon, camera, transition, and beats: one action per spoken phrase such as walk, money or time, so the 3D stage follows the voice; style and palette). On-screen numbers must be said in the narration |
| 6 | Voiceover | 3 | Piper | no | script → `voiceovers` (WAV, duration, word timings); re-times scenes to the audio; cached |
| 7 | Video Production | 3 | Built-in renderer, FFmpeg | no | scenes + voiceover → per-scene clips (cached), word-by-word captions, generated or licensed music, SFX, -14 LUFS → `videos.file_path`, cover, `videos.assets` licence records |
| 8 | Quality Control | 3 | FFmpeg | no | video → `qc_score` from 9 measured checks, `qc_report`; sends back to the earliest stage that can fix it below the threshold |
| 9 | SEO & Metadata | 4 | LLM (rule-based fallback at the usage cap) | yes | video + script → 3 checked titles (no clickbait, shouting or unsaid numbers), description with sources, credits and a computer-generated narration note, hashtags, keywords |
| 10 | Organic Marketing | 5 | LLM (rule-based fallback at the usage cap) | yes | video → `social_promotions` drafts for TikTok, Instagram Reels, X and Reddit communities, with each community's self-promotion rules, suggested times and UTM links; optional square cut. Never posts |
| — | YouTube Publisher (not an agent) | 4 | YouTube OAuth | no | approved video → resumable upload at the next free slot → `publishing_records`; quota tracked in `api_usage`; never uploads twice |
| 11 | Analytics | 6 | YouTube Analytics | no | uploads → `video_analytics` at 24 h / 48 h / 7 d (once final, after YouTube's 2-3 day lag) + daily rows for 28 days; retention curve and traffic sources at 7 d |
| 12 | Continuous Improvement | 6 | none (statistics only) | no | analytics + `experiments` → concluded experiments, `learned_preferences` (topic category bonus), optional new defaults |

## Learning loop

The Improvement agent never changes strategy because of one video. It runs explicit experiments (`experiments` table: hypothesis, variable, variants, minimum sample size) on average % viewed:

- **Animation style** and **narrator voice**: when the setting is *auto*, the Animation Director and Voiceover agents ask `learning.assign()` for the variant with the fewest videos so far, so variants stay balanced. A rework keeps the video's variant.
- **Hook length**: observed from each script (≤6 words vs 7-12), not assigned.

A variant wins only when every variant has the minimum sample (`experiment_min_samples`, default 6) and the leader's gap over the runner-up is more than twice its standard error. The winner becomes the default when you apply it (or automatically with `auto_apply_learnings`). Topic categories get −5..+5 points in the Strategist's score (`past_performance` in the breakdown) from how their retention compares to the channel average.
