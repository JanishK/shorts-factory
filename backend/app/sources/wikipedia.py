"""Wikipedia: most-read articles (with 5-day view history) for momentum, and
article text for research. Free; Wikimedia asks for a descriptive User-Agent."""
from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import quote

from app.sources.common import Candidate, http_get

FEED = "https://en.wikipedia.org/api/rest_v1/feed/featured/{y}/{m:02d}/{d:02d}"
API = "https://en.wikipedia.org/w/api.php"

# Most-read lists are dominated by celebrities, sport and deaths, which do not
# suit an explainer channel; skip pages whose description marks them as such.
PERSON_OR_EVENT = re.compile(
    r"\b(born|actor|actress|singer|rapper|footballer|cricketer|player|politician|president|wrestler|"
    r"musician|band|album|song|film|television series|tv series|season|episode|league|cup|championship|"
    r"tournament|election|video game|died|death of|businessman|youtuber|influencer|model)\b", re.I)


def most_read(day: date | None = None, limit: int = 40) -> list[Candidate]:
    day = day or (date.today() - timedelta(days=1))
    data = http_get(FEED.format(y=day.year, m=day.month, d=day.day)).json()
    arts = (data.get("mostread") or {}).get("articles", [])
    out = []
    for a in arts[:limit]:
        title = a.get("normalizedtitle") or a.get("title", "").replace("_", " ")
        desc = a.get("description") or ""
        if not title or title.startswith(("Special:", "Main Page")) or PERSON_OR_EVENT.search(desc):
            continue
        hist = [h.get("views", 0) for h in a.get("view_history", [])]
        views = a.get("views", hist[-1] if hist else 0)
        prev = hist[:-1]
        base = sum(prev) / len(prev) if prev else 0
        growth = (views / base - 1) if base else None
        # Signal blends absolute attention and growth, capped to 0-100.
        signal = min(100.0, (views / 5000) * 10 + (max(growth or 0, 0) * 40))
        out.append(Candidate(
            title=title, source_platform="wikipedia",
            url=(a.get("content_urls") or {}).get("desktop", {}).get("page"),
            summary=(a.get("extract") or "")[:600] or None, category=None,
            signal=round(signal, 1), growth_rate=round(growth, 3) if growth is not None else None,
            raw={"views": views, "description": desc},
        ))
    return out


def search(query: str, limit: int = 3) -> list[str]:
    data = http_get(API, params={"action": "query", "list": "search", "srsearch": query, "srlimit": limit,
                                 "format": "json"}).json()
    return [r["title"] for r in data.get("query", {}).get("search", [])]


def external_links(title: str, limit: int = 40) -> list[str]:
    """External reference links cited by an article (used to find independent sources)."""
    data = http_get(API, params={"action": "parse", "page": title, "prop": "externallinks", "redirects": 1,
                                 "format": "json"}).json()
    links = data.get("parse", {}).get("externallinks", [])
    return [u if u.startswith("http") else "https:" + u for u in links[:limit]]


def article_text(title: str, max_chars: int = 6000) -> tuple[str, str]:
    """Return (plain text, canonical URL) for an article."""
    data = http_get(API, params={"action": "query", "prop": "extracts", "explaintext": 1, "redirects": 1,
                                 "titles": title, "format": "json"}).json()
    pages = data.get("query", {}).get("pages", {})
    page = next(iter(pages.values()), {})
    text = page.get("extract", "")
    real = page.get("title", title)
    return text[:max_chars], f"https://en.wikipedia.org/wiki/{quote(real.replace(' ', '_'))}"
