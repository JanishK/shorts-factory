# API requirements and setup

Cost tiers used throughout this project:

- **Free**: open source or no account charges, ever.
- **Free tier**: no charge up to a quota or plan limit; beyond it you are throttled or must pay/apply. These are *not* described as free.
- **Paid**: billed per use from the first call, even if a trial credit exists.

All credentials go in `.env` (copy `.env.example`). Restart the stack after editing. The Settings page shows which variables are set; values are never displayed.

| Service | Tier | Phase | Env vars | Used by | Key limits |
|---|---|---|---|---|---|
| PostgreSQL | Free | 1 | `DATABASE_URL` | everything | — |
| Ollama (local LLM) — **default** | Free | 2 | `LLM_PROVIDER=ollama`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | research, strategist, script, animation, SEO, marketing, improvement | Runs on your hardware; ~8 GB free RAM for a 7B model |
| Claude API (optional upgrade) | **Paid** | 2 | `LLM_PROVIDER=claude`, `ANTHROPIC_API_KEY`, `CLAUDE_MODEL` | same as above | Per-token billing; blocked while budget caps are $0 |
| YouTube Data API v3 | Free tier | 2, 4 | `YOUTUBE_API_KEY` | trend discovery, publishing | 10,000 units/day per Google Cloud project; `search.list` ≈ 100 units, `videos.list` ≈ 1, upload ≈ 1,600 (check the current quota table) |
| YouTube OAuth 2.0 | Free tier | 4 | `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI` | publishing, analytics | Uploads from unaudited projects are locked to **private** until YouTube's API compliance audit is passed |
| YouTube Analytics API | Free tier | 6 | (same OAuth client) | analytics | Separate quota; data for your own channel only |
| Reddit API | Free tier | 2 | `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT` | trend discovery, marketing research | ~100 requests/min with OAuth; free for non-commercial use, commercial use needs Reddit's approval |
| RSS/Atom feeds | Free | 2 | — | trend discovery, research | Respect each site's terms and caching headers |
| Wikipedia / Wikimedia | Free | 2 | — | research, pageview trends | Descriptive User-Agent required; polite rate |
| NewsAPI.org (optional) | Free tier | 2 | `NEWSAPI_KEY` | trend discovery | Free plan is for development only, not production |
| Google Trends (optional) | Free tier (limited alpha) | 2 | — | trend discovery | Official API requires applying for access; unofficial scrapers are **not** used |
| TikTok Creative Center | — | — | — | — | No public API. Shown as unavailable; not scraped |
| Instagram trends | — | — | — | — | Graph API has no trends endpoint. Not used |
| Piper TTS | Free | 3 | `PIPER_BINARY`, `PIPER_VOICES_DIR` | voiceover | Runs on CPU; check each voice model's licence |
| FFmpeg | Free | 3 | `FFMPEG_BINARY` | production, QC | — |
| Remotion | Free (≤3-person company) | 3 | — | production | Companies with more than 3 people need a paid licence |
| Whisper (local) | Free | 3 | `WHISPER_MODEL` | captions timing, QC | CPU is slow for large models; `base` is enough for 10 s clips |

## How to connect each service

### Ollama (Phase 2, default)
1. With Docker: the `ollama` service starts automatically. Pull the model once: `docker compose exec ollama ollama pull qwen2.5:7b`.
2. Without Docker: install from ollama.com, run `ollama pull qwen2.5:7b`, keep `OLLAMA_BASE_URL=http://localhost:11434`.
3. A different model can be set with `OLLAMA_MODEL`. 16 GB RAM recommended; a GPU makes it faster but is not required.

### Claude API (optional upgrade, only when the channel earns money)
1. Create an API key at console.anthropic.com → API Keys, and add a payment method.
2. Set `LLM_PROVIDER=claude` and `ANTHROPIC_API_KEY=...` in `.env`. `CLAUDE_MODEL` defaults to `claude-opus-5-5`; see [COSTS.md](COSTS.md) for cheaper options.
3. Raise the daily and monthly budget in Settings (they default to $0, which blocks every paid call).

### YouTube Data API key (Phase 2)
1. console.cloud.google.com → create a project (e.g. "shorts-factory").
2. APIs & Services → Library → enable **YouTube Data API v3** (and **YouTube Analytics API** for Phase 6).
3. Credentials → Create credentials → API key → restrict it to the YouTube Data API. Put it in `YOUTUBE_API_KEY`.

### YouTube OAuth (Phase 4)
1. Same project → OAuth consent screen → External → add yourself as a test user. Scopes: `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`.
2. Credentials → Create OAuth client ID → Web application → authorised redirect URI `http://localhost:8000/api/integrations/youtube/callback`.
3. Put the client ID and secret in `.env`. In Phase 4 a *Connect YouTube* button on the Settings page will run the OAuth flow.
4. To publish videos publicly through the API, submit the project for the YouTube API Services audit (form linked from the quota page). Until approved, uploads will be private and you can make them public by hand in YouTube Studio.

### Reddit (Phase 2)
1. reddit.com/prefs/apps → *create another app* → type **script**.
2. Copy the client ID (under the app name) and secret. Set `REDDIT_USER_AGENT` to something like `shorts-factory/0.1 by u/yourname`.
3. If the channel becomes a commercial business, review Reddit's Data API terms for commercial use.

### Piper, FFmpeg, Whisper, Remotion (Phase 3)
The Docker image installs FFmpeg. Piper voices (`.onnx` + `.json`) are downloaded into `PIPER_VOICES_DIR`; the Phase 3 setup script will fetch a default set. Remotion runs inside the worker image with Chromium.
