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
| Kokoro TTS (default narrator) | Free | 3 | `PIPER_VOICES_DIR` | voiceover | `kokoro-onnx` package; model files (~115 MB) downloaded once. Apache 2.0 |
| Piper TTS (fallback) | Free | 3 | `PIPER_VOICES_DIR` | voiceover | Python package; voices downloaded once. Check each voice's training-data licence |
| FFmpeg | Free | 3 | `FFMPEG_BINARY` | production, QC | — |
| Built-in renderer | Free | 3 | — | production | Pillow + FFmpeg; no browser, no licence terms |
| Whisper (local) | Free | — | — | not used | Not needed: captions come from the script with timings from the synthesis (saves compute) |

## How to connect each service

### Ollama (Phase 2, default)
1. With Docker: the `ollama` service starts automatically. Pull the model once: `docker compose exec ollama ollama pull qwen2.5:7b`.
2. Without Docker: install from ollama.com, run `ollama pull qwen2.5:7b`, keep `OLLAMA_BASE_URL=http://localhost:11434`.
3. A different model can be set with `OLLAMA_MODEL`. 16 GB RAM recommended; a GPU makes it faster but is not required.

### Claude API (optional upgrade, only when the channel earns money)
1. Create an API key at console.anthropic.com → API Keys, and add a payment method.
2. Set `LLM_PROVIDER=claude` and `ANTHROPIC_API_KEY=...` in `.env`. `CLAUDE_MODEL` defaults to `claude-opus-5-5`; see [COSTS.md](COSTS.md) for cheaper options.
3. Raise the daily and monthly budget in Settings (they default to $0, which blocks every paid call).
4. To use Claude for some agents only, keep `LLM_PROVIDER=ollama` and list them in `CLAUDE_AGENTS`, e.g. `CLAUDE_AGENTS=scriptwriter`. Those agents use the local model whenever there is no key, the budget is spent, or a Claude call fails.

### YouTube Data API key (Phase 2)
1. console.cloud.google.com → create a project (e.g. "shorts-factory").
2. APIs & Services → Library → enable **YouTube Data API v3** (and **YouTube Analytics API** for Phase 6).
3. Credentials → Create credentials → API key → restrict it to the YouTube Data API. Put it in `YOUTUBE_API_KEY`.

### YouTube OAuth (Phase 4)
1. Same project → OAuth consent screen → External → add yourself as a test user. Scopes: `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`.
2. Credentials → Create OAuth client ID → Web application → authorised redirect URI `http://localhost:8000/api/integrations/youtube/callback`.
3. Put the client ID and secret in `.env`, plus `SECRET_KEY` (the token is stored encrypted with it) and ideally `DASHBOARD_PASSWORD`. Restart.
4. Settings → *YouTube channel* → **Connect YouTube**. Sign in with the account that owns the channel and allow access. You come back to Settings with the channel name shown.
5. Each upload uses 1,600 of the 10,000 daily quota units (about 6 uploads a day); the Settings card shows today's use. Uploads go out privately with a publish time at your next free slot (*Schedule uploads*), or with the visibility you choose.
6. To publish videos publicly through the API, submit the project for the YouTube API Services audit (form linked from the quota page). Until approved, uploads will be private and you can make them public by hand in YouTube Studio.

### Reddit (Phase 2)
1. reddit.com/prefs/apps → *create another app* → type **script**.
2. Copy the client ID (under the app name) and secret. Set `REDDIT_USER_AGENT` to something like `shorts-factory/0.1 by u/yourname`.
3. If the channel becomes a commercial business, review Reddit's Data API terms for commercial use.

### Piper voices and FFmpeg (Phase 3)
The Docker image installs FFmpeg and the Inter font. Download the voices once (about 200 MB):

```bash
docker compose exec worker python -m app.media.download_voices   # or, without Docker: python -m app.media.download_voices
```

They go to `PIPER_VOICES_DIR` (`/app/media/voices` in Docker). The Piper integration shows *model missing* until they are there.

| Personality | Voice | Training data licence |
|---|---|---|
| curious_explainer, calm_narrator | en_US-ljspeech-high | LJ Speech: public domain |
| energetic_host, documentary | en_US-libritts_r-medium (speakers 20 and 90) | LibriTTS-R: CC BY 4.0, credit "LibriTTS-R" in the description |

To change a voice or speaker, edit `PERSONALITIES` in `backend/app/media/tts.py`.

### Your own music (optional)
Put licensed tracks in `MEDIA_ROOT/library/music/` with a `licenses.json` next to them, e.g. `{"calm.mp3": {"license": "CC BY 4.0", "attribution": "Artist name", "source_url": "https://..."}}`, then set *Background music* to *library* in Settings. Tracks without a licence entry are never used. The default, *generated*, composes an original bed for each video.

## TikTok (Content Posting API, free)

1. Create an app at developers.tiktok.com, add the **Login Kit** and **Content Posting API** products, and request the `video.publish` and `video.upload` scopes.
2. Register an HTTPS redirect URI that ends in `/api/integrations/tiktok/callback` and set `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` and `TIKTOK_REDIRECT_URI` in `.env`.
3. In Settings, press Connect TikTok. Each approved Short is queued for TikTok at the same time as its YouTube slot.
4. Until TikTok audits the app, direct posts are forced private (the code falls back to SELF_ONLY on its own). Set `tiktok_post_mode` to `inbox` to send videos to your TikTok drafts instead; you tap Post in the app. TikTok allows at most 5 pending drafts per 24 hours.
5. Every post is marked as AI-generated.
