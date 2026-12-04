"""Agent 1: Trend Discovery.

Collects candidates from every available source, merges duplicates (within a
run and against stored topics), scores momentum from data, and queues the
strongest fresh topics for research. A source that fails is logged and
skipped; the stage fails only if every source fails.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import func, select

from app.learned import topic_bonus
from app.models import TrendingTopic, VideoIdea
from app.orchestrator.base import BaseAgent, StageContext, StageResult, TransientError
from app.sources import reddit, rss, wikipedia, youtube
from app.sources.common import Candidate, dedupe_key, similarity

MERGE_THRESHOLD = 0.6
CROSS_PLATFORM_BONUS = 12
RESEARCH_RETRY_DAYS = 7
# Platforms we cannot access through a permitted API. Reported, never scraped.
UNAVAILABLE = {
    "google_trends": "Official API is limited-access alpha",
    "tiktok": "No public API",
    "instagram": "No trends API",
}


def _sources(settings: dict) -> dict[str, Callable[[], list[Candidate]]]:
    src: dict[str, Callable[[], list[Candidate]]] = {
        "wikipedia": wikipedia.most_read,
        "rss": lambda: [c for url in settings["rss_feeds"] for c in _safe_feed(url)],
    }
    if reddit.configured():
        src["reddit"] = lambda: reddit.top_today(settings["reddit_subreddits"])
    if youtube.configured():
        src["youtube"] = youtube.most_popular
    return src


_feed_errors: list[str] = []


def _safe_feed(url: str) -> list[Candidate]:
    try:
        return rss.fetch_feed(url)
    except Exception as e:  # noqa: BLE001 - one broken feed must not stop the others
        _feed_errors.append(f"{url}: {e}")
        return []


def merge(cands: list[Candidate]) -> list[dict]:
    """Group near-duplicate candidates across sources. YouTube items are other
    creators' videos: they only boost matching topics and never become topics
    themselves (we don't copy other channels)."""
    groups: list[dict] = []
    for c in sorted(cands, key=lambda c: c.source_platform == "youtube"):
        match = next((g for g in groups if similarity(g["title"], c.title) >= MERGE_THRESHOLD), None)
        if match:
            match["platforms"].add(c.source_platform)
            match["signal"] = max(match["signal"], c.signal)
            if c.growth_rate is not None:
                match["growth"] = max(match["growth"] or c.growth_rate, c.growth_rate)
            match["summary"] = match["summary"] or c.summary
            if c.url and c.source_platform != "youtube":
                match["raw"].setdefault("urls", []).append(c.url)
            continue
        if c.source_platform == "youtube":
            continue
        groups.append({"title": c.title, "platforms": {c.source_platform}, "signal": c.signal, "growth": c.growth_rate,
                       "url": c.url, "summary": c.summary, "category": c.category, "primary": c.source_platform,
                       "raw": {**c.raw, "urls": [c.url] if c.url else []}})
    for g in groups:
        g["score"] = round(min(100.0, g["signal"] + CROSS_PLATFORM_BONUS * (len(g["platforms"]) - 1)), 1)
    return groups


class TrendDiscoveryAgent(BaseAgent):
    key, name, phase = "trend_discovery", "Trend Discovery", 2
    description = "Scans permitted sources (Wikipedia most-read, RSS, Reddit and YouTube when connected) for rising subjects and stores de-duplicated topics."
    implemented = True

    def run(self, ctx: StageContext) -> StageResult:
        db, s = ctx.db, ctx.settings
        _feed_errors.clear()
        cands: list[Candidate] = []
        by_source: dict[str, int] = {}
        failed: dict[str, str] = {}
        for name, fn in _sources(s).items():
            try:
                items = fn()
                by_source[name] = len(items)
                cands.extend(items)
                ctx.log("info", f"{name}: {len(items)} candidates")
            except Exception as e:  # noqa: BLE001
                failed[name] = str(e)[:300]
                ctx.log("warn", f"{name} unavailable: {e}")
        for err in _feed_errors:
            ctx.log("warn", f"feed skipped: {err[:300]}")
        if not cands and failed:
            raise TransientError("All trend sources failed: " + "; ".join(f"{k}: {v}" for k, v in failed.items()))

        now = ctx.run.created_at
        recent = db.scalars(select(TrendingTopic).where(TrendingTopic.last_seen_at >= now - timedelta(days=90))).all()
        new = updated = 0
        touched: list[TrendingTopic] = []
        for g in merge(cands):
            key = dedupe_key(g["title"])
            existing = next((t for t in recent if t.dedupe_key == key or similarity(t.title, g["title"]) >= MERGE_THRESHOLD), None)
            if existing:
                existing.times_seen += 1
                existing.last_seen_at = now
                existing.platforms_seen = sorted(set(existing.platforms_seen) | g["platforms"])
                existing.trend_score = max(existing.trend_score or 0, g["score"])
                if g["growth"] is not None:
                    existing.growth_rate = g["growth"]
                updated += 1
                touched.append(existing)
            else:
                t = TrendingTopic(title=g["title"][:300], dedupe_key=key, source_platform=g["primary"], source_url=g["url"],
                                  summary=g["summary"], category=g["category"], trend_score=g["score"],
                                  growth_rate=g["growth"], platforms_seen=sorted(g["platforms"]), raw=g["raw"],
                                  last_seen_at=now)
                db.add(t)
                recent.append(t)
                touched.append(t)
                new += 1
        db.flush()

        # Low-usage rule: if enough ideas are already waiting for review, collect
        # topics (cheap, no model calls) but research none of them this run.
        waiting = db.scalar(select(func.count()).select_from(VideoIdea).where(VideoIdea.status == "proposed", VideoIdea.needs_longer_format.is_(False))) or 0
        if waiting >= s["idea_backlog_size"]:
            ctx.log("info", f"{new} new, {updated} seen again; research skipped: {waiting} ideas already waiting for review")
            return StageResult(output={
                "new_topics": new, "updated_topics": updated, "by_source": by_source, "failed_sources": failed,
                "unavailable_sources": UNAVAILABLE, "selected_topic_ids": [], "skipped_reason": "idea backlog full"})

        # Pick the strongest fresh topics for research, honouring the cool-down.
        cooldown = now - timedelta(days=s["topic_cooldown_days"])
        recently_used = set(db.scalars(select(VideoIdea.topic_id).where(VideoIdea.created_at >= cooldown)))
        # A topic whose research failed (too few sources) waits a week before another try;
        # otherwise the same top-scored failures are picked every run and block the rest.
        retry_after = (now - timedelta(days=RESEARCH_RETRY_DAYS)).isoformat()
        fresh = [t for t in touched if t.decision != "rejected" and t.id not in recently_used
                 and (t.research_status == "none"
                      or (t.research_status == "failed" and (t.raw or {}).get("research_failed_at", "") < retry_after))]
        prefs = s.get("learned_preferences") or {}
        fresh.sort(key=lambda t: (t.trend_score or 0) + 2 * topic_bonus(t.title, prefs), reverse=True)
        selected = fresh[: s["research_batch_size"]]
        for t in selected:
            t.research_status = "queued"
        ctx.log("info", f"{new} new, {updated} seen again; {len(selected)} queued for research")
        return StageResult(output={
            "new_topics": new, "updated_topics": updated, "by_source": by_source, "failed_sources": failed,
            "unavailable_sources": UNAVAILABLE, "selected_topic_ids": [t.id for t in selected],
        })
