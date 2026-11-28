from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urlparse

import httpx

from app.config import get_settings
from app.orchestrator.base import TransientError


@dataclass
class Candidate:
    """A possible topic found by a source, before de-duplication."""

    title: str
    source_platform: str
    url: str | None = None
    summary: str | None = None
    category: str | None = None
    signal: float = 0.0       # source-specific strength, normalised 0-100 by the source
    growth_rate: float | None = None
    published: datetime | None = None
    raw: dict = field(default_factory=dict)


def http_get(url: str, *, params: dict | None = None, headers: dict | None = None) -> httpx.Response:
    s = get_settings()
    try:
        r = httpx.get(url, params=params, timeout=s.http_timeout_seconds, follow_redirects=True,
                      headers={"User-Agent": s.http_user_agent, **(headers or {})})
    except httpx.HTTPError as e:
        raise TransientError(f"GET {urlparse(url).netloc} failed: {e}") from e
    if r.status_code == 429 or r.status_code >= 500:
        raise TransientError(f"GET {urlparse(url).netloc} returned {r.status_code}")
    r.raise_for_status()
    return r


STOPWORDS = set("""a an the of and or to in on for with by at from as is are was were be been it its this that these those
how why what who when where which new study scientists researchers reveals reveal finds found says say could may might
will just about into over after before than more most first ever your you we our their they he she his her has have had
do does did not no""".split())


def tokens(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return [w for w in re.findall(r"[a-z0-9]+", text) if w not in STOPWORDS and len(w) > 1]


def dedupe_key(title: str) -> str:
    toks = sorted(set(tokens(title)))[:12]
    return "-".join(toks)[:300] or title.lower()[:300]


def similarity(a: str, b: str) -> float:
    ta, tb = set(tokens(a)), set(tokens(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style|nav|footer|header|aside)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def domain(url: str | None) -> str:
    if not url:
        return ""
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host
