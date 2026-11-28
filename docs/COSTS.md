# Cost breakdown

> **Chosen setup: Tier 1 (completely free/local), decided 28 Nov 2026.** This is now the default configuration: Ollama runs a local model, every paid API is off, and the budget caps default to $0 so nothing can spend money by accident. Upgrade to Tier 2 only once the channel earns money (see *When to upgrade* at the end).

Estimates for **4 Shorts/day (~120/month)** with discovery every 6 hours. Hardware you already own and electricity are not counted. Every figure below is an estimate from stated assumptions; the dashboard will show actual spend per agent once Phase 2 records real token usage.

## Assumptions behind the AI numbers

Claude prices (Anthropic first-party, per million tokens, November 2026):

| Model | Input | Output |
|---|---|---|
| Claude Opus 5.5 (`claude-opus-5-5`, project default) | $4.00 | $20.00 |
| Claude Sonnet 5.5 (`claude-sonnet-5-5`) | $2.00 | $10.00 |
| Claude Haiku 5.5 (`claude-haiku-5-5`) | $0.10 | $0.50 |

Estimated tokens (including reasoning tokens, before caching):

| Work | Input | Output |
|---|---|---|
| One produced video (script, animation direction, QC text check, SEO, marketing) | ~20k | ~12k |
| One discovery run (research synthesis + scoring of a shortlist) | ~30k | ~10k |

Monthly: 120 videos + 120 discovery runs ≈ **6.0M input + 2.6M output tokens**.

| Model | Monthly estimate |
|---|---|
| Opus 5.5 for everything | ≈ $24 + $52 = **~$76** |
| Sonnet 5.5 for everything | ≈ $12 + $26 = **~$38** |
| Haiku 5.5 for everything | ≈ $0.60 + $1.30 = **~$2** |
| Mixed: Opus for research/scripts, Haiku for SEO/marketing/QC text | **~$45-55** |

Prompt caching (repeated system prompts and channel style guide) and the Batch API (50% off for non-urgent discovery work) can cut these by roughly a third to a half. Model choice is yours; it can be set per agent in Phase 2. The default budget caps in Settings ($2/day, $30/month) are a safety net and are lower than the Opus estimate, so raise them deliberately when you choose a model.

## Tier 1: completely free / local — about **$0/month** cash ✅ selected

| Item | Choice | Tier |
|---|---|---|
| Reasoning, scripts | Local open-weight model via Ollama (default `qwen2.5:7b`; any 7-14B instruct model works) | Free |
| Trends | RSS, Wikipedia pageviews, YouTube Data API within quota, Reddit within non-commercial terms | Free / free tier within quota |
| Voice | Piper | Free |
| Animation + render | Built-in renderer (Pillow) + FFmpeg, on your machine | Free |
| Captions | Word timings from the voice synthesis | Free |
| Music | Original/procedural or CC0 tracks; YouTube Audio Library | Free |
| Hosting | Your own computer (must be on when the schedule runs) | Free |

Trade-offs: a local model writes noticeably weaker, more generic scripts and is worse at fact-checking; a 16 GB+ RAM machine is needed, a GPU helps. Viable for testing the pipeline, risky for channel quality.

## Tier 2: mostly free with selected paid APIs — about **$5-80/month** (recommended)

Everything in Tier 1, plus:

| Item | Choice | Tier | Monthly |
|---|---|---|---|
| Reasoning, research, scripts | Claude API (model mix above) | Paid | ~$2-76 |
| Optional always-on server | Small VPS (2 vCPU / 4 GB) if your computer can't stay on | Paid | ~$5-20 |

This is the best quality-per-dollar setup: paid AI only where judgment matters, everything heavy runs locally.

## Tier 3: advanced production — about **$150-500/month**

| Item | Example | Tier | Monthly (verify current prices) |
|---|---|---|---|
| Claude, Opus for all agents, more research depth | Claude API | Paid | ~$80-150 |
| Premium neural voices | ElevenLabs or similar | Paid subscription | ~$20-100 |
| AI image/illustration generation for scene assets | Image generation API | Paid per image | ~$20-100 |
| Licensed music + SFX library | Subscription stock library | Paid | ~$15-50 |
| Cloud GPU / render server | GPU VPS or on-demand render | Paid | ~$20-100 |
| Trend data | Official Google Trends API access (if granted), paid social listening tool | Free tier / paid | $0-100 |

Only worth it once Tier 2 videos show which formats retain viewers; spending more before then mostly buys more of what may not work.

## When to upgrade

Switching is configuration only (`LLM_PROVIDER=claude`, an API key, and raising the budget caps), so it can be done stage by stage:

1. **First upgrade, when revenue covers ~$5-15/month:** Claude for the Scriptwriter and Research agents only (biggest quality gain per dollar), using Haiku or Sonnet. Everything else stays local.
2. **Next, when a format is proven:** a premium voice for the best-performing series.
3. Keep rendering, captions and analytics local regardless; they gain little from paid services.

## What does not cost money but has limits

- **YouTube Data API**: 10,000 units/day. With uploads at ~1,600 units each, 4 uploads use ~6,400, leaving ~36 searches. Discovery must lean on cheap calls and caching. Higher quota needs an application to Google.
- **YouTube Partner Program**: monetising Shorts requires 1,000 subscribers and 10M valid Shorts views in 90 days (or the long-form watch-hours route). Revenue is not expected in the first months.
