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

## Phase 2 — Research ✅ · Tier 1 (free/local)

Everything in Phase 2 runs at $0 with a local model served by Ollama.

- **LLM client** (`app/llm.py`): Ollama (default) or Claude (off). JSON-schema output for every call, schema check plus one retry on malformed output, response cache (`llm_cache` table), a daily model-call cap, and the model is unloaded 2 minutes after use. Settings shows whether Ollama is reachable and the model pulled.
- **Trend Discovery**: Wikipedia most-read (growth vs 7-day average, people/event pages filtered out), six science RSS feeds; Reddit and YouTube `mostPopular` when their free keys are added. Cross-source merging, matching against stored topics (`times_seen`), 30-day cool-down. YouTube results only boost topics, never create them. Google Trends, TikTok and Instagram are reported as unavailable, not scraped.
- **Research & Fact-Checking**: up to 4 sources from at least 2 different sites (topic articles, Wikipedia, then Wikipedia's own references on reliable sites). The model extracts claims; a claim is *verified* only when its key terms and every number appear in sources from 2+ sites. Sensitive subjects are flagged and not marked verified.
- **Strategist**: momentum (25) and competition (10) from data, the other 65 points from a fixed rubric, clamped per criterion. Ideas below the minimum score or on saturated topics are archived.
- **Scriptwriter**: 3 candidates; rule checks for length, hook, filler phrases, numbers traceable to verified facts, and 2-4 scenes; one retry with the exact problems; stories that cannot fit are flagged `needs_longer_format`. The script appears in Video Studio as a draft.
- Dashboard: Trends page shows source status, research (verified vs unverified claims, sources) and a *Write script* button for approved ideas.
- 57 automated tests (24 new), with fixtures standing in for the live sites.

**Remaining from Phase 2**: the live sources and Ollama could not be reached from the build sandbox, so the first discovery run on your machine is the real check of feed parsing and model output quality. Strategy weights from past performance arrive in Phase 6.

## Phase 3 — Production ✅ · Tier 1 (free/local)

- **Visual identity**: three styles (flat motion graphics, extruded "educational 3D", cinematic with vignette), each with its own palette; Inter font; 12 original icons and a mascot, Dot, all drawn in code.
- **Built-in renderer** (Pillow + FFmpeg) instead of Remotion, to avoid running a headless browser: four layouts (headline, counting number, big icon, mascot with speech bubble), four camera moves, four transitions, word-by-word captions. Each scene is a cached clip, so edits re-render only what changed.
- **Animation Director**: one model call per video picks layout, on-screen phrase, icon, camera and transition per scene. Invalid choices fall back to rules; on-screen numbers must be said in the narration. At the daily model cap it uses the rule-based plan instead of stopping.
- **Voiceover**: Piper with four voice personalities and speed control; word timings from the synthesis (no Whisper needed); narration cached; scenes re-timed to the audio.
- **Video Production**: original generated music bed (or your licensed library), ducked under the voice, transition sounds, two-pass loudness normalisation to -14 LUFS, 1080×1920 H.264/AAC MP4, cover frame, licence record for every asset.
- **Quality Control**: 9 measured checks worth 100 points (format, duration, sync, loudness, dead air/black frames, captions vs script, script and on-screen accuracy vs verified facts, licences, scene coverage). Below 85 it sends the run back to the earliest stage that can fix it, at most twice.
- **Video Studio**: video player, QC report with licences, editable scenes and a re-render button.
- 67 automated tests (10 new), including a full render through QC with real FFmpeg.

**Remaining from Phase 3**: real Piper voices could not be downloaded in the build sandbox, so narration was tested with a stand-in; the first run on your machine is the real listening test.

## Phase 4 — Publishing ✅

- **Login**: optional single-operator password (`DASHBOARD_PASSWORD`), signed HttpOnly session cookie, lockout after repeated failures, every route protected.
- **YouTube connection**: *Connect YouTube* in Settings runs Google's OAuth flow; the token is encrypted with `SECRET_KEY`, refreshed automatically, revocable with *Disconnect*.
- **Uploads**: resumable, chunked uploads with resume after server errors; Education category, tags, `containsSyntheticMedia` from Settings; private with a publish time at the next free slot (channel time zone), or your chosen visibility. Quota is counted (1,600 units per upload, 10,000 a day) and blocks before going over. A stage retry never uploads twice.
- **SEO agent**: three titles checked for clickbait, shouting, unsaid numbers and length; description with the best sources, licence credits and a note that narration is computer-generated; `#Shorts` plus topic hashtags; keywords within YouTube's limit. One model call, with a rule-based fallback at the cap.
- **Approval gate**: the video shows *awaiting approval* in Video Studio; publishing waits for you, even for runs started directly at publishing.
- **Video Studio**: title choice and description/tag editing (same checks), publishing status with the YouTube link.
- 81 automated tests (14 new).

**Remaining from Phase 4**: the real Google sign-in and first upload happen on your machine (tested here against a mock of the documented API). Uploads stay private until your Google Cloud project passes YouTube's audit.

## Phase 5 — Marketing ✅

- **Organic Marketing agent**: one model call drafts a TikTok caption, an Instagram Reels caption, an X post and a plain Reddit title. Drafts with clickbait, engagement bait ("like and subscribe", "tag a friend") or numbers the script doesn't say are replaced by rule-based text.
- **Communities**: picked by subject (for example space, biology, history), plus a creator space. When Reddit keys are set, each community's posted rules are read and drafts say plainly when self-promotion is restricted ("don't post your video; join discussions instead"). Without keys, drafts say the rules were not checked.
- **Schedule and links**: suggested times relative to the YouTube slot (X +30 min, TikTok +1 h, Instagram +2 h, Reddit next day), updated with the real slot and link (with UTM tags) once the video is uploaded.
- **Square cut** (optional setting): a 1080×1080 version over a blurred fill, for feeds.
- **Marketing Centre**: drafts grouped by video with copy, edit, *I posted this* and skip. Re-running the agent replaces drafts but keeps what you posted.
- 86 automated tests (5 new).

**Remaining from Phase 5**: nothing is posted for you, by design. Referral clicks are not collected automatically.

## Phase 6 — Intelligence ✅

- **Analytics agent**: reads your channel's private YouTube Analytics once a day. YouTube's numbers settle 2-3 days late, so each milestone is captured only once its days are final: 24 h (from day 3), 48 h (from day 4) and 7 days with the retention curve and traffic sources (from day 9), plus one row per day for the first 28 days. One to four small API calls per video; nothing is estimated or filled in from public counts.
- **Continuous Improvement agent**: no model calls, just statistics. It runs three experiments: animation style and narrator voice (assigned to videos in balanced rotation when those settings are *auto*) and hook length (observed from scripts). A variant wins only when every variant has the minimum number of videos (6 by default) and its lead in average % viewed is more than twice the standard error. Results are written to the experiment's history with a plain-language conclusion.
- **Feeding back**: winners become the default when you press *Make … the default* on the Analytics page, or automatically if you turn on *auto-apply* in Settings › Learning. Topic categories that hold viewers better or worse than your average get −5 to +5 points in the Strategist's idea score, once a category has enough videos.
- **Autopilot tuning**: the production target never rises above your setting. It is halved when more than half of the last two days' production runs failed, and production pauses while twice the daily target is waiting for your review (no point rendering videos that can't be approved or uploaded yet). Analytics runs daily once something is uploaded.
- **Analytics page**: views, subscribers and engagement by day, best videos, performance by topic, style and voice, the 7-day retention curve with traffic sources, and every experiment with its per-variant numbers.
- 96 automated tests (10 new), with YouTube Analytics replaced by a mock of its documented report format.

**Remaining from Phase 6**: real analytics start about 3 days after your first upload. With 3 Shorts a day, the style and voice experiments need roughly 1-2 weeks of uploads (6 per variant) before they can conclude, and they may stay open if the variants perform alike.
