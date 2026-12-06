"""Lint a title and its on-screen thumbnail/cover text together."""
from __future__ import annotations

import re

from app.sources.common import similarity

VAGUE = ("this", "stuff", "things", "something", "amazing", "crazy", "incredible", "best ever")
TITLE_VISIBLE = 60       # characters before a Shorts title is cut off in feeds
COVER_MAX_WORDS = 5


def lint_package(title: str, cover_text: str = "") -> list[str]:
    p = []
    t, c = title.strip(), cover_text.strip()
    if not t:
        return ["empty title"]
    if len(t) > TITLE_VISIBLE:
        p.append(f"title is {len(t)} chars; only about {TITLE_VISIBLE} show in feeds")
    low = t.lower()
    p += [f"vague word '{v}'" for v in VAGUE if re.search(rf"\b{v}\b", low)]
    if not re.search(r"\d|[A-Z][a-z]+", t[1:]):
        p.append("no number or proper noun in the title")
    if c:
        if len(c.split()) > COVER_MAX_WORDS:
            p.append(f"cover text is over {COVER_MAX_WORDS} words")
        if similarity(t, c) > 0.8 or low == c.lower():
            p.append("cover text just repeats the title")
        elif similarity(t, c) > 0.5:
            p.append("cover text overlaps the title heavily; add a different angle")
    return p
