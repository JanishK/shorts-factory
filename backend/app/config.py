"""Environment-driven configuration.

Secrets and infrastructure come from environment variables (see .env.example).
Behavioural settings that the operator changes from the dashboard (daily target,
quality threshold, ...) live in the `system_settings` table instead; see
app/settings_service.py.
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Infrastructure
    database_url: str = "postgresql+psycopg://shorts:shorts@localhost:5432/shorts"
    redis_url: str = ""  # optional; Phase 1 queues jobs in PostgreSQL
    cors_origins: str = "http://localhost:5173,http://localhost:8080"
    media_root: str = "./media"
    log_level: str = "INFO"

    # Outbound HTTP. Wikimedia asks for a User-Agent with a way to contact you,
    # e.g. "ShortsFactory/0.2 (you@example.com)".
    http_user_agent: str = "ShortsFactory/0.2 (personal research tool)"
    http_timeout_seconds: float = 20.0

    # Dashboard access. Set DASHBOARD_PASSWORD to require a login. SECRET_KEY signs
    # sessions and encrypts the stored YouTube token; generate one with
    # python -c "import secrets; print(secrets.token_urlsafe(32))"
    dashboard_password: str = ""
    secret_key: str = ""
    dashboard_url: str = "http://localhost:8080"

    # Worker
    worker_poll_seconds: float = 2.0
    # Parallel assembly-line caps (jobs of each lane running at once). Keep the
    # heavy lanes at 1 on a 16 GB machine.
    lane_llm_concurrency: int = 1
    lane_render_concurrency: int = 1
    lane_audio_concurrency: int = 1
    lane_light_concurrency: int = 3
    worker_heartbeat_timeout_seconds: int = 30

    # AI. Default is Tier 1 (free/local): a local model served by Ollama.
    # Set LLM_PROVIDER=claude (and ANTHROPIC_API_KEY) to switch to the paid Claude API.
    llm_provider: str = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    anthropic_api_key: str = ""
    # LLM_PROVIDER=claude_cli: Claude via the Claude Code CLI on your plan (no API key).
    claude_cli_path: str = "claude"
    claude_cli_model: str = "sonnet"
    claude_cli_timeout_seconds: int = 600
    claude_model: str = "claude-opus-5-5"
    # Agents that use Claude even while LLM_PROVIDER=ollama, e.g. "scriptwriter".
    # They fall back to the local model when there is no key or the budget is spent.
    claude_agents: str = ""

    # YouTube (OAuth client for uploads + analytics; API key for public data)
    youtube_api_key: str = ""
    youtube_region: str = "US"
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri: str = "http://localhost:8000/api/integrations/youtube/callback"

    # TikTok (official Content Posting API; client key/secret from developers.tiktok.com)
    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""
    tiktok_redirect_uri: str = "http://localhost:8000/api/integrations/tiktok/callback"

    # Reddit
    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    reddit_user_agent: str = ""

    # News
    newsapi_key: str = ""

    # Local tools (paths / binaries)
    piper_voices_dir: str = "./voices"
    ffmpeg_binary: str = "ffmpeg"


@lru_cache
def get_settings() -> Settings:
    return Settings()
