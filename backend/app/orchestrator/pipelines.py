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

# Assembly line: each lane has its own workers and a concurrency cap, so a slow
# stage (LLM, 3D render) never holds up fast ones, while the heavy stages stay
# at one job at a time so a 16 GB machine is not exhausted. Stages not listed
# run in the "light" lane. Caps can be changed with LANE_<NAME>_CONCURRENCY.
LANES: dict[str, tuple[str, ...]] = {
    "llm": ("research", "strategist", "scriptwriter", "animation_director", "seo", "marketing"),
    "render": ("video_production",),
    "audio": ("voiceover",),
    "light": ("trend_discovery", "quality_control", "publishing", "analytics", "improvement"),
}
DEFAULT_LANE_CAPS: dict[str, int] = {"llm": 1, "render": 1, "audio": 1, "light": 3}
