# Keeping ongoing production cheap

Once the system is built, making Shorts uses **no Claude sessions and no paid APIs**. Everything runs on your machine, and the design avoids work that is not needed.

## No paid calls at runtime
- The language model is a local model served by Ollama (`LLM_PROVIDER=ollama`, the default).
- Daily and monthly budget caps default to **$0**. Any stage that would spend money is blocked with `budget_exceeded` instead of running.
- Trend sources are free (Wikipedia, RSS; Reddit and YouTube use free keys within their quotas).

## Fewer model calls
| Control | Where | Default |
|---|---|---|
| Research skipped when enough ideas already wait for your review | Settings → Research → *Idea backlog size* | 6 |
| Topics researched per discovery run | *Research batch size* | 3 |
| Hard daily limit on model calls (cached answers don't count) | Settings → Budget & usage → *Max LLM calls per day* | 40 |
| Response cache: the same prompt is never generated twice | `llm_cache` table | always on |
| Topics already used are not researched again | *Topic cool-down days* | 30 |
| Weak ideas archived before any script is written | *Minimum idea score* | 55 |

Collecting trends costs no model calls, so discovery can run often; research and scripts only happen when they are needed.

## Less compute
- The model is unloaded from memory 2 minutes after its last call (`keep_alive`), so it isn't holding RAM between runs.
- One worker processes one stage at a time; nothing runs in parallel unless you start more workers.
- Autopilot is off by default. When on, it stops once the daily video target is met.
- Rendering uses Pillow + FFmpeg, not a headless browser: about 15-25 s of CPU for a 10-second video.
- Each rendered scene is cached (14 days). Editing one scene, or a QC re-render, re-renders only that scene.
- Narration is cached by text, voice and speed, so re-renders never re-synthesise it.
- Caption timings come from the synthesis, so no speech-recognition model is downloaded or run.
- The Animation Director makes one model call per video, and switches to its rule-based plan at the daily cap instead of stopping.
- Analytics and Continuous Improvement make no model calls: analytics is 1-4 small API requests per video once a day, and learning is plain arithmetic.
- Autopilot produces fewer videos when most recent runs failed, and pauses production while twice the daily target is waiting for your review.

## Expected load (CPU only, 7B model)
Roughly 4-8 model calls per Short: research and scoring for each topic (not every topic becomes a video), one or two for the script, one for the storyboard. At 5-15 tokens/s that is a few minutes of CPU per video, plus 15-25 s of rendering and a few seconds of narration.

## Claude-written mode (2026-12-19)
Set `LLM_PROVIDER=claude_cli` in `.env` to let every agent (research, strategist, scriptwriter, animation director, SEO, marketing) use Claude through the `claude` CLI signed in with your plan. No API key, no per-token bill, but it uses plan usage: roughly 6-8 short calls per Short. Set the daily target to 3 in Settings. Revert with `LLM_PROVIDER=ollama`. Story/hook rules from the Master Animation skill are already in the script prompt (PR 51).
