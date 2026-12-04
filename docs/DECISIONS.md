# Decision log

## D1. PostgreSQL as the job queue (no Redis in Phase 1)
At 3-5 videos/day the system runs a few hundred stage executions daily. `SELECT … FOR UPDATE SKIP LOCKED` gives safe multi-worker claiming, and keeping jobs next to domain data means one transaction covers "stage succeeded + script saved + next stage queued". Redis stays an option behind the same engine API if volume grows 100×.

## D2. Plain-Python orchestrator; LangGraph only inside agents if useful
The spec suggested LangGraph for orchestration. The top-level workflow here is a fixed, mostly linear pipeline that must be durable across restarts, visible in a dashboard, and retryable per stage. A small engine over database rows does that with less machinery and is fully unit-tested. Where an individual agent needs multi-step tool-using reasoning (e.g. research), it can use LangGraph or the Claude tool-use loop internally without affecting the rest.

## D3. Agents communicate only through the database
No direct agent-to-agent calls or shared memory. Gives traceability (every video → research → sources), crash safety and a dashboard that reflects reality.

## D4. Discovery and production are separate pipelines
Discovery outputs a ranked shortlist; production runs per approved idea. This puts the human approval of ideas in a natural place, and a bad trend scan never wastes rendering time.

## D5. Secrets in environment only
API keys and OAuth client secrets live in `.env`; the database and API never hold or return them. The dashboard shows set/not set. Entering keys through the UI was rejected: it would put secrets in the DB and in browser traffic for little benefit on a single-operator system.

## D6. Honest status over polished emptiness
Agents, integrations and charts show *not built*, *not configured*, *no data yet* instead of placeholder numbers. Stats are computed only from recorded executions.

## D7. Approval-first publishing
`auto_publish` defaults to false. Production runs pause at the gate before publishing. Matches the spec and the YouTube unaudited-upload restriction.

## D8. Status columns are strings
Avoids enum migrations each phase. Valid values are documented in models and enforced in code.

## D9. Tier 1 (free/local) is the default; Claude is an opt-in upgrade
Chosen by Janish on 28 Nov 2026: run completely free until the channel earns money. Agents declare a virtual `llm` requirement that resolves to the configured provider (`LLM_PROVIDER=ollama` by default, `claude` optional). Budget caps default to $0, so a paid call is impossible until the caps are raised deliberately. Because a local 7B model is weaker, Phase 2 leans on data-driven scoring, multiple candidates with rule checks, source cross-checking outside the model, and human approval (see ROADMAP Phase 2).

## D10. Short default duration (8 s) with a longer-format escape hatch
Matches the spec's 5-10 s start, but the Scriptwriter flags topics that cannot be told honestly in that time rather than compressing them.

## D11. Built-in renderer instead of Remotion
Remotion renders React in headless Chromium: good-looking, but it needs Node, a browser and a lot of CPU and RAM per frame. Janish asked for ongoing production to use as little as possible, so Phase 3 draws frames with Pillow and pipes them to FFmpeg. A 10-second Short renders in about 15-25 s of CPU, scenes are cached individually, and there is no licence question (Remotion needs a paid licence for companies over 3 people). The trade-off is a simpler motion-graphics look; Remotion could be added later as a second renderer behind the same scene format if the channel needs richer animation.

## D12. No Whisper: caption timings come from the synthesis
Captions are the script itself, and the narration is synthesised from the same text, so transcribing the audio back would only re-discover what is already known. Timings are taken sentence by sentence from Piper and split across words by phoneme count. This removes a model download and several seconds of CPU per video.

## D13. Production keeps going at the daily model cap
The Animation Director has a rule-based plan (icon from keywords, counting number when the narration has one, mascot for the payoff). When the daily model-call cap is reached it uses that plan instead of blocking, so a video already in production can finish without extra model calls.

## D14. One shared password, signed cookies, no user accounts
The system has one operator. A password in `.env` plus an HMAC-signed session cookie protects every route without a user table, password resets or a session store. It stays off until set so a fresh install works immediately; Settings warns while it is off. Multi-user accounts can replace it later behind the same `require_user` dependency.

## D16. Experiments use plain statistics, not a model
The Continuous Improvement agent compares variant averages with a two-standard-error rule instead of asking a language model what worked. It costs no model calls, gives the same answer every time, and can say "not enough evidence yet". Winners change defaults only when you apply them, unless you turn on auto-apply.

## D17. Production slows down instead of piling up
The scheduler halves the day's production when most recent runs failed and pauses while twice the daily target is waiting for review. Rendering videos that cannot be reviewed or uploaded yet only uses your computer's time, and YouTube's upload quota (about 6 uploads a day) is enforced at upload time anyway.

## D15. Upload privately with a publish time
YouTube's own scheduler (`status.publishAt` on a private upload) publishes at the slot, so nothing on your machine has to be running at that moment and a failed upload is noticed hours before the slot rather than at it.

## D18. Kokoro is the default narrator, Piper the fallback
Janish found the Piper voices robotic. Kokoro-82M (Apache 2.0) through `kokoro-onnx` sounds much closer to a human narrator, runs on a laptop CPU (about 3 s per narration) and needs about 115 MB. Each personality maps to a Kokoro voice; if the Kokoro files are missing the Voiceover agent uses Piper as before.

## D19. 60 fps, eased camera on the content layer, scene fade-outs
Requested 28 Nov 2026 for smoother animation. The camera move now applies only to the content layer (the background no longer jumps between scenes), uses smoothstep easing, and content fades out over the last 0.3 s of a scene. 60 fps roughly doubles render time, which is still a couple of minutes for a 30-second Short.

## D20. One trusted source can verify a plain statement
Chosen by Janish on 28 Nov 2026. Requiring two independent sites left most stories with one fact, too little for a 30-second script. A claim now also counts as verified when one high or medium reliability site (Wikipedia, Britannica, NASA, .gov, .edu and similar) states it, unless the claim is hedged ("could", "reportedly", "some researchers"...), which still needs two sites. Such facts carry `single_source` in the research record.

## D21. Claude writes scripts; the local model stays the fallback
Chosen by Janish on 28 Nov 2026 after the local 7B model kept writing scripts of about 50 words (about 21 s) for 30-second videos. `CLAUDE_AGENTS=scriptwriter` sends only script writing to Claude, within the daily and monthly caps in Settings ($0.50 / $5 configured); with no key, a spent budget or any Claude error the Scriptwriter uses the local model.

## 3D renderer (Blender), optional
- **Why:** the Pillow renderer cannot do characters, depth or real camera moves. Blender is free and scriptable, and its
  EEVEE engine renders on the laptop GPU (Metal on a Mac) in minutes, not hours (measured: 0.63 s/frame at 1080x1920 on
  the Ryzen laptop's integrated graphics).
- **Hand-off by files, not a process:** Docker cannot use the GPU, so Blender runs natively. Video Production writes a job
  to `media/render3d/jobs`; `tools/blender/render_worker.py` (scheduled nightly) renders it to `media/render3d/done`;
  the pipeline then adds captions and audio. Nothing at runtime needs Claude.
- **Never stalls:** the stage waits (not a failed attempt) and falls back to the 2D renderer if Blender reports an error or
  has not picked the job up within `renderer_3d_wait_hours` (default 20).
- **Default stays 2D** until the worker is set up (Settings > Renderer). 3D clips are 30 fps; QC accepts 30 or 60.
- Scene length comes from the storyboard/narration, so 30 s or 60 s Shorts both work (60 s is about 1,800 frames).

## Approval decided by QC score (`auto_review`, on by default)
- **What:** the human gate before publishing is replaced by the QC score. At or above `min_quality_score` (default 80) the
  video is approved and goes on to publishing; below it, it is rejected (status `rejected`, run cancelled, nothing is
  published). The reason is stored on the video (`decision_note`) and in the audit log (actor `auto-review`).
- **Fix attempts first:** a video that scores under the threshold at QC still gets QC's two automatic correction loops
  (it is sent back to the earliest stage that can fix the failed checks). If it is still under the threshold after that, it is rejected.
- **Already waiting videos:** the worker re-applies the rule every minute, and saving `auto_review` or `min_quality_score`
  in Settings applies it at once, so videos waiting for approval are decided too. A video with no QC score is left for a human.
- **Turn off:** Settings > Publishing > auto review (humans approve each video again). `auto_publish` is separate and unchanged.

## 3D renderer: Three.js replaces Blender as the default (2026-12-01)
- **Why:** Samantha asked for Three.js. Blender took about 30 min for a 60 s Short on the Mac mini; Three.js in headless
  Chromium renders on the GPU and encodes straight into ffmpeg. All free and local.
- **How:** `tools/threejs/` consumes the same job files and writes the same `done/<key>.mp4`, progress and report files,
  so the pipeline, QC gate, 2D fallback and dashboard progress are unchanged. Blender was then removed entirely (Samantha: not good for video); `tools/blender/` is gone and the worker is `tools/threejs/render_worker.py`.
- **Trade-offs:** lighting is simpler than Blender's path-traced-style EEVEE look; the font is Impact on macOS, otherwise bundled Liberation Sans Bold.

## Multiple YouTube channels (2026-12-01)

- Each connected Google account/channel is a `channels` row with its own encrypted token, a pause switch, an optional daily upload cap and optional own publish slots (default: the global slots). Reconnecting a known channel updates it; "Add another channel" adds one.
- A video goes to exactly one channel (`videos.channel_id`), chosen when it is published: the channel whose queue frees a slot soonest. We never upload the same video to several channels, which keeps clear of YouTube's repetitive-content policy. Genuinely different content per channel needs per-channel niches in the discovery/strategy stages (not built yet; `channels.niche` is stored but not used).
- Quota is per Google Cloud project, not per channel: all channels share one OAuth client, so about 6 uploads a day (1,600 of 10,000 units each) in total. More volume needs a quota extension request or a second Cloud project with its own OAuth client (not built).
- "Approve and publish all waiting" (`POST /api/videos/publish-batch`) approves every waiting video and deals them round-robin over the enabled channels; slots, caps and quota decide when each goes out, and quota overflow retries automatically.

## Runs stopped by a budget are retried by the watchdog (2026-12-01)

- **Why:** a run that hits a budget (YouTube's 10,000-unit quota, the channel's own upload limit `uploadLimitExceeded`, the paid-API
  cap) ends `blocked` with its stage in `budget_exceeded`. Nothing in the backend retried it, so the video waited forever and, being
  approved, counted against the watchdog's "videos waiting" target until production stopped. On 2026-12-01 two finished Shorts sat
  blocked after YouTube refused uploads at 9 in a day.
- **How:** every check, `ops/watchdog.py` looks at blocked production runs. When the latest refusal is at least 12 hours old it
  retries the oldest blocked stage (`POST /api/executions/{id}/retry`). One run per check: a refusal refreshes the stage's
  `finished_at`, which pushes every blocked run back another 12 hours, so a limit that is still on costs one try per 12 hours,
  not one per blocked run.
- **Why 12 hours:** the limits lift on their own (quota at midnight Pacific, the channel cap about a day after the uploads that
  filled it), and a refused YouTube upload may still be charged against quota.
- **Not retried:** `not_connected`, `disabled` and `not_implemented` stages need a person; they stay blocked.

## The watchdog remembers its timers across restarts (2026-12-01)

- **Why:** `last_discovery` and `last_analytics` lived only in memory, so every start of the watchdog began with a topic search
  and a stats refresh. On 2026-12-01 the Mac's project folder sat on iCloud Desktop; macOS evicted files and reads failed with
  `OSError: Resource deadlock avoided`, which crashed the watchdog and launchd restarted it 83 times in about three hours. Each
  restart started one analytics run: 86 pointless runs, and the Ollama and Docker load that comes with them.
- **How:** both timestamps are saved to `ops/watchdog_state.json` (git-ignored) when a run is started and loaded at startup
  (a time in the future, a missing or a corrupt file is ignored). A restart loop now starts no extra runs.
- **Not changed:** the checks themselves still run on every start. The cause on the Mac was fixed by moving the project out of
  iCloud (a plain folder in the home directory); keep the project, `media/` and `node_modules` out of Desktop and Documents.

## The render worker finds ffmpeg itself (2026-12-02)
- **Why:** the nightly 3D run is started by launchd with only `/usr/bin:/bin:/usr/sbin:/sbin` on PATH, so Homebrew's ffmpeg was not found and every job from that run would have fallen back to 2D. The watchdog's `--watch` worker was not affected.
- **How:** `render_worker.py` looks in `FFMPEG_BIN`, PATH and the Homebrew folders and passes `--ffmpeg` to the Three.js renderer.

## Learning hooks, titles, length and topics from analytics (2026-12-04)
`backend/app/learned.py`, run by the Improvement agent, no model calls. Hook opening style (question/number/"you"/statement) is scored on retention, title features on views, length on how much of each video the typical viewer watches, topics by similarity to the channel's best and worst videos. Every group mean is shrunk toward the channel average and nothing is recommended below 3 videos per style (6 for topics/length), so with little data the defaults stay in charge. Length only ever shortens (60s default), by at most 10s per update, never below 30s, and can be turned off with `auto_tune_length`. The Scriptwriter prefers the learned hook style, SEO orders its titles by learned title score, and the Strategist and Trend Discovery add a small bonus (max ±3) for topics like past winners.
