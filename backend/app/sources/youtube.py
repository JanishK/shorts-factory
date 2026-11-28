"""YouTube Data API: most-popular videos in education and science & tech
(1 quota unit per call). Used only when YOUTUBE_API_KEY is set."""
from __future__ import annotations

import math

from app.config import get_settings
from app.sources.common import Candidate, http_get

CATEGORIES = {"27": "education", "28": "science & technology"}


def configured() -> bool:
    return bool(get_settings().youtube_api_key)


def most_popular() -> list[Candidate]:
    s = get_settings()
    out = []
    for cat_id, cat in CATEGORIES.items():
        data = http_get("https://www.googleapis.com/youtube/v3/videos", params={
            "part": "snippet,statistics", "chart": "mostPopular", "regionCode": s.youtube_region,
            "videoCategoryId": cat_id, "maxResults": 25, "key": s.youtube_api_key}).json()
        for v in data.get("items", []):
            views = int(v.get("statistics", {}).get("viewCount", 0))
            out.append(Candidate(
                title=v["snippet"]["title"], source_platform="youtube",
                url=f"https://www.youtube.com/watch?v={v['id']}", category=cat,
                summary=(v["snippet"].get("description") or "")[:400] or None,
                signal=round(min(100.0, math.log10(max(views, 1)) * 15), 1),
                raw={"video_id": v["id"], "views": views, "channel": v["snippet"].get("channelTitle")},
            ))
    return out
