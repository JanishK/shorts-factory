"""What the channel has learned from its own results: hooks, titles, length, topics.

Everything here is plain statistics over rows already in the database (no
model calls, no API calls). It is built for little data: every group mean is
shrunk toward the channel average (more videos = more trust), and no advice
is given until a group has MIN_GROUP videos and leads by a clear margin.
Missing analytics simply mean no advice, so the defaults stay in charge.
"""
from __future__ import annotations

import math
import re
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.learning import performance
from app.models import Video, VideoAnalytics
from app.sources.common import similarity
from app.toolkit.retention import analyze

MIN_GROUP = 3        # videos a hook/title style needs before it can be recommended
MIN_VIDEOS = 6       # videos with analytics before topic winners/losers or length tuning
SHRINK_K = 5         # pseudo-videos of "channel average" mixed into every group
MIN_LEAD = 2.0       # points of retention a style must beat the average by
MIN_DURATION = 30    # analytics may shorten Shorts, never below this
MAX_STEP = 10        # ...and by at most this many seconds per update

HOOK_STYLES = {
    "question": "a question that the video answers",
    "number": "a surprising number or fact up front",
    "you": "speaking straight to the viewer (\"you\")",
    "statement": "a bold one-line statement",
}


def hook_style(hook: str) -> str:
    h = hook.strip()
    if h.endswith("?") or re.match(r"(?i)^(why|how|what|did|do|does|can|could|is|are|ever)\b", h):
        return "question"
    if re.search(r"\d", h):
        return "number"
    if re.search(r"(?i)\byou(r|'ll|'re)?\b", h):
        return "you"
    return "statement"


def title_features(title: str) -> set[str]:
    t = title.strip()
    f = {"question" if (t.endswith("?") or re.match(r"(?i)^(why|how|what)\b", t)) else "statement"}
    f.add("short" if len(t) <= 45 else "long")
    if re.search(r"\d", t):
        f.add("number")
    return f


def shrunk(values: list[float], overall: float) -> float:
    """Group mean pulled toward the channel average: n/(n+K) of the way to the raw mean."""
    n = len(values)
    return overall if n == 0 else overall + (sum(values) / n - overall) * n / (n + SHRINK_K)


def _views(db: Session) -> dict[int, int]:
    rank = {"7d": 3, "48h": 2, "24h": 1}
    best: dict[int, VideoAnalytics] = {}
    for a in db.scalars(select(VideoAnalytics).where(VideoAnalytics.snapshot.in_(tuple(rank)))):
        if a.video_id not in best or rank[a.snapshot] > rank[best[a.video_id].snapshot]:
            best[a.video_id] = a
    return {k: a.views for k, a in best.items()}


def _ranks(vals: dict[int, float]) -> dict[int, float]:
    order = sorted(vals, key=lambda k: vals[k])
    n = len(order)
    return {k: (i / (n - 1) if n > 1 else 0.5) for i, k in enumerate(order)}


def compute(db: Session) -> dict:
    """The learned_preferences block (hook_styles, title_features, topics, duration_s). {} keys when too little data."""
    data = performance(db)
    out: dict = {"videos_with_data": len(data)}
    if not data:
        return out
    overall = sum(r for *_, r in data) / len(data)

    # Hooks: retention by opening style.
    by: dict[str, list[float]] = {}
    for v, script, r in data:
        if script and script.hook:
            by.setdefault(hook_style(script.hook), []).append(r)
    scores = {k: round(shrunk(rs, overall) - overall, 2) for k, rs in by.items() if len(rs) >= MIN_GROUP}
    out["hook_styles"] = scores
    best = max(scores, key=scores.get) if scores else None
    out["best_hook_style"] = best if best and scores[best] >= MIN_LEAD else None

    # Titles: views (log) by title features, relative to the channel average.
    views = _views(db)
    lv = {v.id: math.log1p(views.get(v.id, 0)) for v, *_ in data if v.id in views}
    if len(lv) >= MIN_VIDEOS:
        avg = sum(lv.values()) / len(lv)
        tf: dict[str, list[float]] = {}
        for v, *_ in data:
            if v.id in lv and v.chosen_title:
                for f in title_features(v.chosen_title):
                    tf.setdefault(f, []).append(lv[v.id])
        out["title_features"] = {k: round(shrunk(x, avg) - avg, 3) for k, x in tf.items() if len(x) >= MIN_GROUP}

    # Topics: blend of retention rank and views rank -> winners and losers (idea titles).
    if len(data) >= MIN_VIDEOS and len(lv) >= MIN_VIDEOS:
        rr = _ranks({v.id: r for v, _, r in data if v.id in lv})
        vr = _ranks({k: lv[k] for k in rr})
        comp = {k: (rr[k] + vr[k]) / 2 for k in rr}
        titles = {v.id: v.idea.title for v, *_ in data if v.id in comp and v.idea}
        ordered = sorted((k for k in comp if k in titles), key=lambda k: comp[k], reverse=True)
        k = max(2, len(ordered) // 4)
        out["winners"] = [titles[i] for i in ordered[:k]]
        out["losers"] = [titles[i] for i in ordered[-k:]]

    # Length: shorten when viewers leave well before the end.
    dur = [(v.duration_s, v) for v, *_ in data if v.duration_s]
    if len(dur) >= MIN_VIDEOS:
        stats = []
        for d, v in dur:
            a = db.scalars(select(VideoAnalytics).where(VideoAnalytics.video_id == v.id, VideoAnalytics.avg_view_duration_s.is_not(None))
                           .order_by(VideoAnalytics.id.desc())).first()
            if a:
                stats.append((d, a.avg_view_duration_s))
        if len(stats) >= MIN_VIDEOS:
            md, mw = median(d for d, _ in stats), median(w for _, w in stats)
            if mw / md < 0.6:   # the typical viewer leaves before 60% of the video
                out["duration_suggestion_s"] = max(MIN_DURATION, round(mw * 1.4 / 5) * 5)
    # Retention curves: how many viewers leave in the first 3 seconds, and where the usual cliff is.
    leaks, cliffs = [], []
    for v, *_ in data:
        a = db.scalars(select(VideoAnalytics).where(VideoAnalytics.video_id == v.id, VideoAnalytics.snapshot == "7d")).first()
        if a and a.retention_curve and v.duration_s:
            r = analyze(a.retention_curve, v.duration_s)
            if r:
                leaks.append(r["hook_leak"])
                cliffs.append(r["cliff_at_s"] / v.duration_s)
    if len(leaks) >= MIN_VIDEOS:
        out["hook_leak"] = round(median(leaks), 3)
        out["cliff_at_ratio"] = round(median(cliffs), 2)
    return out


def effective_duration(settings: dict) -> int:
    """Target length: the configured one, or a shorter one analytics suggested (never longer, never < 30s)."""
    base = int(settings["video_duration_seconds"])
    learned = (settings.get("learned_preferences") or {}).get("duration_s")
    if settings.get("auto_tune_length", True) and learned:
        return max(min(base, MIN_DURATION), min(base, int(learned)))
    return base


def next_duration(settings: dict, suggestion: int | None) -> int | None:
    """Step toward the suggestion, shortening only and by at most MAX_STEP seconds per update."""
    if not suggestion:
        return None
    cur = effective_duration(settings)
    if suggestion >= cur:
        return None
    return max(suggestion, cur - MAX_STEP, MIN_DURATION)


def hook_bonus(hook: str, prefs: dict) -> float:
    return float((prefs.get("hook_styles") or {}).get(hook_style(hook), 0))


def title_bonus(title: str, prefs: dict) -> float:
    tf = prefs.get("title_features") or {}
    return sum(tf.get(f, 0) for f in title_features(title))


def topic_bonus(title: str, prefs: dict) -> int:
    """-3..+3 for a new topic from how close it is to past winners vs losers (0 without enough data)."""
    w, lo = prefs.get("winners") or [], prefs.get("losers") or []
    if not w or not lo:
        return 0
    sw = max((similarity(title, t) for t in w), default=0.0)
    sl = max((similarity(title, t) for t in lo), default=0.0)
    return max(-3, min(3, round((sw - sl) * 10)))


def hook_advice(prefs: dict) -> str:
    s = prefs.get("best_hook_style")
    text = (f"On this channel, hooks that open with {HOOK_STYLES[s]} have held viewers best; prefer that style when it fits the facts. "
            if s in HOOK_STYLES else "")
    if (prefs.get("hook_leak") or 0) > 0.35:
        text += "Viewers usually leave within the first 3 seconds, so open with the single most surprising fact in under 8 words. "
    return text
