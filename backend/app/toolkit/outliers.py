"""Rank videos by their multiple over the channel's own median views (not by subscriber count)."""
from __future__ import annotations

from statistics import median


def rank_outliers(videos: list[dict], min_videos: int = 5) -> list[dict]:
    """videos: [{"channel", "title", "views"}]. Channels with < min_videos are skipped.

    Returns the input dicts plus "multiple", best first.
    """
    by: dict[str, list[dict]] = {}
    for v in videos:
        by.setdefault(v["channel"], []).append(v)
    out = []
    for vs in by.values():
        if len(vs) < min_videos:
            continue
        med = median(v["views"] for v in vs)
        if med <= 0:
            continue
        out += [{**v, "multiple": round(v["views"] / med, 2)} for v in vs]
    return sorted(out, key=lambda v: -v["multiple"])
