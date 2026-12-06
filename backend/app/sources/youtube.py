"""YouTube Data API: most-popular videos in education and science & tech
(1 quota unit per call). Used only when YOUTUBE_API_KEY is set."""
from __future__ import annotations

import math

import httpx

from app.config import get_settings
from app.sources.common import Candidate, http_get
from app.toolkit.outliers import rank_outliers

CATEGORIES = {"27": "education", "28": "science & technology"}


def configured() -> bool:
    return bool(get_settings().youtube_api_key)


def _chart(cat_id: str | None) -> dict | None:
    s = get_settings()
    params = {"part": "snippet,statistics", "chart": "mostPopular", "regionCode": s.youtube_region,
              "maxResults": 25, "key": s.youtube_api_key}
    if cat_id:
        params["videoCategoryId"] = cat_id
    try:
        return http_get("https://www.googleapis.com/youtube/v3/videos", params=params).json()
    except httpx.HTTPStatusError as e:
        # YouTube has no most-popular chart for some categories in some regions (404 videoChartNotFound).
        if e.response.status_code == 404:
            return None
        raise


def most_popular() -> list[Candidate]:
    out = []
    charts = [(cat, _chart(cat_id)) for cat_id, cat in CATEGORIES.items()]
    charts = [(cat, data) for cat, data in charts if data is not None]
    if not charts:  # neither category chart exists in this region: use the overall chart
        data = _chart(None)
        charts = [("general", data)] if data is not None else []
    for cat, data in charts:
        # Outlier multiple: views over the median of this chart, so a video that beats its
        # peers counts for more than one that is simply big.
        ranked = rank_outliers([{"channel": cat, "title": v["id"], "views": int(v.get("statistics", {}).get("viewCount", 0))}
                                for v in data.get("items", [])])
        multiple = {r["title"]: r["multiple"] for r in ranked}
        for v in data.get("items", []):
            views = int(v.get("statistics", {}).get("viewCount", 0))
            m = multiple.get(v["id"], 1.0)
            out.append(Candidate(
                title=v["snippet"]["title"], source_platform="youtube",
                url=f"https://www.youtube.com/watch?v={v['id']}", category=cat,
                summary=(v["snippet"].get("description") or "")[:400] or None,
                signal=round(min(100.0, math.log10(max(views, 1)) * 15 + min(15.0, 5 * math.log2(max(m, 1.0)))), 1),
                raw={"video_id": v["id"], "views": views, "outlier_multiple": m, "channel": v["snippet"].get("channelTitle")},
            ))
    return out
