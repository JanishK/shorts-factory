"""RSS/Atom news feeds. Free, no credentials."""
from __future__ import annotations

import calendar
from datetime import UTC, datetime

import feedparser

from app.sources.common import Candidate, domain, http_get, strip_html


def fetch_feed(url: str, now: datetime | None = None, max_age_hours: float = 72) -> list[Candidate]:
    now = now or datetime.now(UTC)
    parsed = feedparser.parse(http_get(url).content)
    out = []
    for e in parsed.entries[:40]:
        title = (e.get("title") or "").strip()
        if not title:
            continue
        ts = e.get("published_parsed") or e.get("updated_parsed")
        published = datetime.fromtimestamp(calendar.timegm(ts), UTC) if ts else None
        age_h = (now - published).total_seconds() / 3600 if published else max_age_hours / 2
        if age_h > max_age_hours:
            continue
        out.append(Candidate(
            title=title,
            source_platform="rss",
            url=e.get("link"),
            summary=strip_html(e.get("summary", ""))[:600] or None,
            signal=max(0.0, 100.0 * (1 - age_h / max_age_hours)) * 0.6,  # fresher = stronger; RSS alone is a weak signal
            published=published,
            raw={"feed": domain(url)},
        ))
    return out
