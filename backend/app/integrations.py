"""Registry of external services and local tools.

Status is computed honestly:
  * credentials_present  - the env vars are set (values are never exposed)
  * implemented          - the integration code exists in this build
  * status               - "ready" only when both are true; otherwise
                            "not_built", "not_configured" or "missing_binary"

Cost tiers:
  free       - open source / no account charges
  free_tier  - has a limited free allowance; you pay or are throttled above it
  paid       - billed per use from the first call
"""
import shutil
from dataclasses import dataclass, field

from app.config import Settings


@dataclass(frozen=True)
class Integration:
    key: str
    name: str
    purpose: str
    cost_tier: str
    phase: int
    env_vars: tuple[str, ...] = ()
    binary_setting: str | None = None  # Settings attribute holding a binary name/path
    implemented: bool = False
    notes: str = ""
    docs_url: str = ""
    optional: bool = False
    used_by: tuple[str, ...] = field(default_factory=tuple)


LLM_USERS = ("research", "strategist", "scriptwriter", "animation_director", "seo", "marketing", "improvement")
LLM_PROVIDERS = ("ollama", "claude")

INTEGRATIONS: tuple[Integration, ...] = (
    Integration("postgres", "PostgreSQL", "Primary database and job queue", "free", 1,
                env_vars=("DATABASE_URL",), implemented=True),
    Integration("ollama", "Ollama (local LLM)", "Research synthesis, scoring, scripts, metadata - default, runs on your machine", "free", 2,
                env_vars=("OLLAMA_BASE_URL", "OLLAMA_MODEL"), used_by=LLM_USERS, implemented=True,
                notes="Default AI provider (Tier 1). No per-use cost; needs ~8 GB free RAM for a 7B model. Weaker than Claude at writing and fact-checking.",
                docs_url="https://ollama.com"),
    Integration("claude", "Claude API (Anthropic)", "Higher-quality research, scoring and scripts - optional upgrade", "paid", 2,
                env_vars=("ANTHROPIC_API_KEY",), used_by=LLM_USERS, optional=True, implemented=True,
                notes="Optional upgrade (Tier 2). Billed per token from the first call. Used only when LLM_PROVIDER=claude; budget caps are enforced before each call.",
                docs_url="https://docs.claude.com/en/api/overview"),
    Integration("youtube_data", "YouTube Data API v3", "Most-popular education/science videos as a trend signal (1 quota unit per call)", "free_tier", 2,
                env_vars=("YOUTUBE_API_KEY",), used_by=("trend_discovery", "publishing"), implemented=True, optional=True,
                notes="No charge, but a 10,000 unit/day quota. A search costs 100 units; an upload about 1,600.",
                docs_url="https://developers.google.com/youtube/v3/getting-started"),
    Integration("youtube_oauth", "YouTube OAuth 2.0", "Upload to your channel and read private analytics", "free_tier", 4,
                env_vars=("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET", "SECRET_KEY"), used_by=("publishing", "analytics"),
                implemented=True,
                notes="Uploads from an unaudited Google Cloud project are locked to private until the project passes YouTube's API audit.",
                docs_url="https://developers.google.com/youtube/v3/guides/authentication"),
    Integration("youtube_analytics", "YouTube Analytics API", "Retention, views, subscribers, traffic sources", "free_tier", 6,
                env_vars=("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET", "SECRET_KEY"), used_by=("analytics",),
                implemented=True, notes="Uses the same YouTube connection. Separate quota from the Data API; data lags 2-3 days.",
                docs_url="https://developers.google.com/youtube/analytics"),
    Integration("tiktok_oauth", "TikTok Content Posting API", "Post each approved Short to TikTok (direct post or to your drafts)", "free", 4,
                env_vars=("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "SECRET_KEY"), used_by=("publishing",),
                implemented=True, optional=True,
                notes="Free. Until TikTok audits the app, direct posts are private only; sending to drafts has no such limit.",
                docs_url="https://developers.tiktok.com/doc/content-posting-api-get-started"),
    Integration("reddit", "Reddit API", "Trending discussions and community discovery", "free_tier", 2,
                env_vars=("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USER_AGENT"), used_by=("trend_discovery", "marketing"),
                implemented=True, optional=True,
                notes="Free for low-volume non-commercial use (100 req/min with OAuth). Commercial use needs Reddit's approval.",
                docs_url="https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki"),
    Integration("rss", "RSS / Atom news feeds", "News, science and tech headlines", "free", 2,
                used_by=("trend_discovery", "research"), implemented=True, notes="No credentials. Feed list is editable in Settings."),
    Integration("wikipedia", "Wikipedia / Wikimedia APIs", "Fact cross-checking and pageview trends", "free", 2,
                used_by=("trend_discovery", "research"), implemented=True,
                notes="No credentials. Set HTTP_USER_AGENT with a contact address, as Wikimedia asks."),
    Integration("newsapi", "NewsAPI.org", "Broader news search", "free_tier", 2, env_vars=("NEWSAPI_KEY",), optional=True,
                used_by=("trend_discovery",), notes="Free Developer plan is for development only (not production use) and delays articles 24h."),
    Integration("google_trends", "Google Trends", "Search interest momentum", "free_tier", 2, optional=True,
                used_by=("trend_discovery",),
                notes="Google's official Trends API is in limited alpha (application required). Unofficial scrapers are not used because they break Google's terms."),
    Integration("tiktok_creative_center", "TikTok Creative Center", "TikTok trend signals", "free", 2, optional=True,
                used_by=("trend_discovery",),
                notes="No public API. Shown as unavailable; the system will not scrape it."),
    Integration("piper", "Piper TTS (local)", "Offline neural voiceovers", "free", 3,
                used_by=("voiceover",), implemented=True, docs_url="https://github.com/OHF-Voice/piper1-gpl",
                notes="Python package piper-tts plus voice files in PIPER_VOICES_DIR (run scripts/download_voices.sh once)."),
    Integration("ffmpeg", "FFmpeg (local)", "Audio/video encoding, mixing, loudness and probing", "free", 3,
                binary_setting="ffmpeg_binary", used_by=("video_production", "quality_control"), implemented=True),
    Integration("renderer", "Built-in animation renderer", "Draws scenes, the mascot and captions (Pillow + FFmpeg)", "free", 3,
                used_by=("video_production",), implemented=True,
                notes="Replaces Remotion to keep compute low: no headless browser. Fonts: Inter (OFL) or DejaVu."),
    Integration("whisper", "Whisper (local)", "Speech recognition for transcript checks", "free", 3, optional=True,
                used_by=("quality_control",),
                notes="Not needed: captions and narration both come from the script text. Left out to save compute."),
)


def resolve(key: str, settings: Settings) -> str:
    """Map the virtual "llm" requirement to the configured provider."""
    if key == "llm":
        return settings.llm_provider if settings.llm_provider in LLM_PROVIDERS else "ollama"
    return key


def status(integ: Integration, settings: Settings) -> dict:
    missing_env = [v for v in integ.env_vars if not getattr(settings, v.lower(), "")]
    binary_found = None
    if integ.binary_setting:
        binary_found = shutil.which(getattr(settings, integ.binary_setting)) is not None

    probe = None
    if integ.key == "ollama" and integ.implemented and not missing_env:
        from app.llm import probe_ollama  # local import avoids a cycle
        probe = probe_ollama(settings)
    missing_dep = None
    if integ.key == "piper":
        from app.media.tts import missing_voices, piper_installed
        if not piper_installed():
            missing_dep = "missing_binary"
        elif missing_voices(settings.piper_voices_dir):
            missing_dep = "model_missing"
    elif integ.key in ("youtube_oauth", "youtube_analytics") and integ.implemented and not missing_env:
        from app.db import SessionLocal
        from app.youtube import connected_channel
        with SessionLocal() as db:
            if connected_channel(db) is None:
                missing_dep = "not_connected"
    elif integ.key == "tiktok_oauth" and integ.implemented and not missing_env:
        from app.db import SessionLocal
        from app.tiktok import connected_channel as tt_channel
        with SessionLocal() as db:
            if tt_channel(db) is None:
                missing_dep = "not_connected"
    elif integ.key == "renderer":
        try:
            import numpy  # noqa: F401
            import PIL  # noqa: F401
        except ImportError:
            missing_dep = "missing_binary"

    if not integ.implemented:
        state = "not_built"
    elif missing_env:
        state = "not_configured"
    elif binary_found is False:
        state = "missing_binary"
    elif missing_dep:
        state = missing_dep
    elif probe is not None and not probe["reachable"]:
        state = "unreachable"
    elif probe is not None and not probe["model_installed"]:
        state = "model_missing"
    else:
        state = "ready"

    return {
        "key": integ.key,
        "name": integ.name,
        "purpose": integ.purpose,
        "cost_tier": integ.cost_tier,
        "phase": integ.phase,
        "env_vars": list(integ.env_vars),
        "missing_env_vars": missing_env,
        "credentials_present": not missing_env if integ.env_vars else None,
        "binary_found": binary_found,
        "implemented": integ.implemented,
        "optional": integ.optional,
        "status": state,
        "notes": integ.notes,
        "docs_url": integ.docs_url,
        "used_by": list(integ.used_by),
        "active_llm_provider": (integ.key == resolve("llm", settings)) if integ.key in LLM_PROVIDERS else None,
    }


def all_statuses(settings: Settings) -> list[dict]:
    return [status(i, settings) for i in INTEGRATIONS]
