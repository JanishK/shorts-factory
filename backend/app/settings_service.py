"""Operator-controlled settings stored in `system_settings`.

Each setting has a default, a type and bounds. Unknown keys are rejected so the
dashboard cannot write junk into the table.
"""
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.models import SystemSetting


@dataclass(frozen=True)
class SettingSpec:
    default: Any
    type: type
    description: str
    choices: tuple | None = None
    min: float | None = None
    max: float | None = None


ANIMATION_STYLES = ("auto", "motion_graphics_2d", "educational_3d", "cinematic")
VOICE_PERSONALITIES = ("auto", "calm_narrator", "energetic_host", "curious_explainer", "documentary")

SPECS: dict[str, SettingSpec] = {
    "daily_video_target": SettingSpec(3, int, "Shorts to produce per day", min=0, max=20),
    "video_duration_seconds": SettingSpec(8, int, "Target video length in seconds", min=5, max=60),
    "animation_style": SettingSpec("auto", str, "Animation style (auto = chosen per video, or rotated during a style experiment)", choices=ANIMATION_STYLES),
    "renderer": SettingSpec("2d", str, "Video renderer: 2d (built in, fast) or 3d (Three.js on your computer, nightly; falls back to 2d if it is not ready)", choices=("2d", "3d")),
    "renderer_3d_wait_hours": SettingSpec(20, int, "How long a Short waits for the 3D renderer before using the 2d one", min=1, max=72),
    "voice_personality": SettingSpec("curious_explainer", str, "Narrator voice (auto = rotate during a voice experiment)", choices=VOICE_PERSONALITIES),
    "voice_speed": SettingSpec(1.0, float, "Narration speed multiplier", min=0.7, max=1.4),
    "music_source": SettingSpec("generated", str, "Background music: generated (original, free), your licensed library, or none",
                                choices=("generated", "library", "none")),
    "publishing_times": SettingSpec(["12:00", "17:00", "20:00"], list, "Daily publish slots (24h, channel time zone)"),
    "publishing_timezone": SettingSpec("UTC", str, "Time zone for publish slots"),
    "upload_visibility": SettingSpec("private", str, "Visibility for uploads that are not scheduled (unaudited API projects are always private)",
                                     choices=("private", "unlisted", "public")),
    "schedule_uploads": SettingSpec(True, bool, "Upload privately with a publish time at the next free slot"),
    "tiktok_post_mode": SettingSpec("direct", str, "TikTok: direct = post with caption; inbox = send to your TikTok drafts and you tap Post",
                                    choices=("direct", "inbox")),
    "tiktok_privacy": SettingSpec("SELF_ONLY", str, "TikTok visibility for direct posts. TikTok keeps every post private (SELF_ONLY) until it approves the app",
                                  choices=("SELF_ONLY", "PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR")),
    "synthetic_disclosure": SettingSpec(False, bool, "Mark uploads as altered or synthetic content (needed only for realistic synthetic media)"),
    "marketing_platforms": SettingSpec(["tiktok", "instagram", "x", "reddit"], list,
                                       "Platforms to draft promotion posts for (you post them yourself)"),
    "marketing_square_cut": SettingSpec(False, bool, "Also export a square 1080x1080 version for feeds (a few seconds of extra encoding)"),
    "experiment_min_samples": SettingSpec(6, int, "Videos needed per variant before an experiment can conclude", min=3, max=50),
    "auto_apply_learnings": SettingSpec(False, bool, "Apply a concluded experiment's winner to the defaults automatically"),
    "auto_tune_length": SettingSpec(True, bool, "Let analytics shorten the target video length when viewers leave early (never longer, never under 30s)"),
    "learned_preferences": SettingSpec({}, dict, "Written by the Continuous Improvement agent"),
    "auto_publish": SettingSpec(False, bool, "Publish without human approval (keep off until quality is proven)"),
    "auto_review": SettingSpec(True, bool, "Decide approval from the QC score: at or above the score below is approved and published, under it rejected. Off = you review every video"),
    "autopilot_enabled": SettingSpec(False, bool, "Let the scheduler start pipelines automatically"),
    "trend_discovery_interval_hours": SettingSpec(6, int, "Hours between automatic trend scans", min=4, max=24),
    "min_quality_score": SettingSpec(80, int, "QC score needed for approval. Below it a video gets up to two automatic fixes, then is rejected", min=50, max=100),
    "max_stage_attempts": SettingSpec(3, int, "Retries per pipeline stage before failing", min=1, max=10),
    "rss_feeds": SettingSpec([
        "https://www.sciencedaily.com/rss/top/science.xml",
        "https://phys.org/rss-feed/",
        "https://www.nasa.gov/news-release/feed/",
        "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
        "https://www.smithsonianmag.com/rss/latest_articles/",
        "https://feeds.arstechnica.com/arstechnica/science",
    ], list, "RSS/Atom feeds scanned for stories"),
    "reddit_subreddits": SettingSpec(["todayilearned", "science", "space", "history", "Damnthatsinteresting"], list,
                                     "Subreddits scanned when Reddit is connected"),
    "research_batch_size": SettingSpec(3, int, "Topics researched per discovery run", min=1, max=20),
    "idea_backlog_size": SettingSpec(6, int, "Skip research while this many ideas are already waiting for review", min=1, max=50),
    "max_llm_calls_per_day": SettingSpec(40, int, "Cap on new language-model calls per day (cached answers don't count)", min=1, max=1000),
    "min_idea_score": SettingSpec(55, int, "Ideas scoring below this are archived instead of proposed", min=0, max=100),
    "topic_cooldown_days": SettingSpec(30, int, "Days before a researched or rejected subject can be proposed again", min=1, max=365),
    # Tier 1 (free/local) default: $0, so no paid call can happen until you raise it.
    "max_daily_budget_usd": SettingSpec(0.0, float, "Hard cap on paid API spend per day ($0 = paid APIs blocked)", min=0, max=1000),
    "max_monthly_budget_usd": SettingSpec(0.0, float, "Hard cap on paid API spend per month ($0 = paid APIs blocked)", min=0, max=10000),
}


class SettingsError(ValueError):
    pass


def _coerce(key: str, value: Any) -> Any:
    spec = SPECS[key]
    if spec.type is float and isinstance(value, int) and not isinstance(value, bool):
        value = float(value)
    if spec.type is int and isinstance(value, float) and value.is_integer():
        value = int(value)
    if not isinstance(value, spec.type) or (spec.type is int and isinstance(value, bool)):
        raise SettingsError(f"{key}: expected {spec.type.__name__}")
    if spec.choices and value not in spec.choices:
        raise SettingsError(f"{key}: must be one of {', '.join(spec.choices)}")
    if spec.min is not None and value < spec.min:
        raise SettingsError(f"{key}: must be >= {spec.min}")
    if spec.max is not None and value > spec.max:
        raise SettingsError(f"{key}: must be <= {spec.max}")
    if key == "publishing_times":
        for t in value:
            parts = str(t).split(":")
            if len(parts) != 2 or not all(p.isdigit() for p in parts) or int(parts[0]) > 23 or int(parts[1]) > 59:
                raise SettingsError("publishing_times: use HH:MM values")
    return value


def get_all(db: Session) -> dict[str, Any]:
    stored = {row.key: row.value for row in db.query(SystemSetting).all()}
    return {k: stored.get(k, spec.default) for k, spec in SPECS.items()}


def get(db: Session, key: str) -> Any:
    row = db.get(SystemSetting, key)
    return row.value if row is not None else SPECS[key].default


def update(db: Session, changes: dict[str, Any], actor: str) -> dict[str, Any]:
    unknown = set(changes) - set(SPECS)
    if unknown:
        raise SettingsError(f"Unknown settings: {', '.join(sorted(unknown))}")
    clean = {k: _coerce(k, v) for k, v in changes.items()}
    for k, v in clean.items():
        row = db.get(SystemSetting, k)
        if row is None:
            db.add(SystemSetting(key=k, value=v, updated_by=actor))
        else:
            row.value = v
            row.updated_by = actor
    return clean


def describe() -> list[dict[str, Any]]:
    return [
        {
            "key": k,
            "default": s.default,
            "type": s.type.__name__,
            "description": s.description,
            "choices": list(s.choices) if s.choices else None,
            "min": s.min,
            "max": s.max,
        }
        for k, s in SPECS.items()
    ]
