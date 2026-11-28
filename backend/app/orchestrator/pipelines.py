"""Workflow definitions: ordered stage lists per pipeline kind.

discovery  - runs every N hours: find topics, research them, rank them.
production - runs per approved idea: script through to publishing.
analytics  - runs on a schedule after publishing: collect stats, learn.

The approval gate sits in front of `publishing`: unless auto-publish is on,
a production run pauses in `awaiting_approval` until a human approves.
"""
PIPELINES: dict[str, list[str]] = {
    "discovery": ["trend_discovery", "research", "strategist"],
    "production": [
        "scriptwriter",
        "animation_director",
        "voiceover",
        "video_production",
        "quality_control",
        "seo",
        "marketing",
        "publishing",
    ],
    "analytics": ["analytics", "improvement"],
}

APPROVAL_GATED_STAGES = {"publishing"}
MAX_REWORK_LOOPS = 2
