"""Agent 3: Viral Content Strategist.

Score (0-100) = data-driven parts + rubric parts:
  trend_momentum      25  from trend score, growth and cross-platform presence (data)
  competition         10  10 minus penalties for similar subjects we already covered (data)
  audience_curiosity  20  LLM rubric
  engagement          15  LLM rubric
  originality         15  LLM rubric
  visual_potential    15  LLM rubric
Ideas below `min_idea_score` are archived. Only researched topics with at
least one verified fact are considered.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.learned import topic_bonus
from app.llm import get_client
from app.models import ResearchRecord, TrendingTopic, VideoIdea
from app.orchestrator.base import BaseAgent, StageContext, StageResult
from app.sources.common import similarity

LIMITS = {"audience_curiosity": 20, "engagement": 15, "originality": 15, "visual_potential": 15}

SYSTEM = (
    "You are the content strategist for an original animated YouTube Shorts channel that explains surprising, "
    "true facts in 5-10 seconds. Be strict: most topics are average. Trending does not mean interesting. "
    "Score honestly using the rubric and justify briefly."
)

RUBRIC = """Rubric:
- audience_curiosity (0-20): would a general viewer stop scrolling? 18-20 = genuinely surprising and easy to grasp; 10 = mildly interesting; 0-5 = niche or dull.
- engagement (0-15): likely to make people comment, share or rewatch.
- originality (0-15): a fresh angle rather than a fact everyone has heard (e.g. "octopuses have three hearts" is well known = low).
- visual_potential (0-15): can it be shown clearly with simple 2D/3D animation, without real footage?
- needs_longer_format: true if it cannot be told accurately in about 20 spoken words."""

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "angle": {"type": "string"},
        "audience_curiosity": {"type": "integer"},
        "engagement": {"type": "integer"},
        "originality": {"type": "integer"},
        "visual_potential": {"type": "integer"},
        "needs_longer_format": {"type": "boolean"},
        "rationale": {"type": "string"},
    },
    "required": ["title", "angle", *LIMITS, "needs_longer_format", "rationale"],
}


def momentum(trend_score: float | None, growth: float | None, platforms: int) -> int:
    base = (trend_score or 0) / 100 * 18
    g = min(max(growth or 0, 0), 2) / 2 * 4
    cross = min(platforms - 1, 2) * 1.5
    return round(min(25, base + g + cross))


def competition(title: str, past_titles: list[str]) -> tuple[int, bool]:
    similar = sum(1 for t in past_titles if similarity(t, title) >= 0.4)
    score = max(0, 10 - 4 * similar)
    return score, score <= 2


class StrategistAgent(BaseAgent):
    key, name, phase = "strategist", "Viral Content Strategist", 2
    description = "Scores researched topics 0-100: momentum and saturation from data, curiosity/engagement/originality/visuals by rubric, with reasons."
    requires, uses_llm, implemented = ("llm",), True, True

    def run(self, ctx: StageContext) -> StageResult:
        ids = ctx.upstream.get("research", {}).get("research_record_ids", [])
        llm = get_client()
        since = ctx.run.created_at - timedelta(days=90)
        past = list(ctx.db.scalars(select(VideoIdea.title).where(VideoIdea.created_at >= since,
                                                                 VideoIdea.status.in_(("approved", "in_production", "produced")))))
        proposed, archived, skipped, cost = [], [], [], 0
        prefs = ctx.settings.get("learned_preferences") or {}
        cat_bonus = prefs.get("category_bonus") or {}
        for rid in ids:
            rec = ctx.db.get(ResearchRecord, rid)
            if rec is None:
                continue
            if not rec.verified_facts or "sensitive_subject" in rec.flags:
                skipped.append({"research_record_id": rid, "reason": "no verified facts" if not rec.verified_facts else "sensitive subject"})
                continue
            topic = ctx.db.get(TrendingTopic, rec.topic_id)
            facts = "\n".join(f"- {f['claim']}" for f in rec.verified_facts)
            prompt = (f"Topic: {topic.title}\nSummary: {rec.summary}\nSuggested angle: {rec.best_angle}\n"
                      f"Verified facts (use only these):\n{facts}\n\n{RUBRIC}\n\n"
                      "Also give a short working title (no clickbait) and the angle for the video.")
            res = llm.json(ctx.db, SYSTEM, prompt, SCHEMA)
            cost += res.cost_usd
            d = res.data
            breakdown = {k: max(0, min(v, int(d[k]))) for k, v in LIMITS.items()}
            breakdown["trend_momentum"] = momentum(topic.trend_score, topic.growth_rate, len(topic.platforms_seen or [1]))
            comp, saturated = competition(d["title"], past)
            breakdown["competition"] = comp
            # Learned from real retention by the Continuous Improvement agent (empty until there is data).
            bonus = int(cat_bonus.get(topic.category or "general", 0)) + topic_bonus(d["title"], prefs)
            if bonus:
                breakdown["past_performance"] = max(-5, min(5, bonus))
            total = max(0, min(100, sum(breakdown.values())))
            status = "proposed" if total >= ctx.settings["min_idea_score"] and not saturated else "archived"
            idea = VideoIdea(topic_id=topic.id, research_record_id=rec.id, title=d["title"][:300], angle=d["angle"],
                             score_total=total, score_breakdown=breakdown, rationale=d["rationale"],
                             oversaturated=saturated, needs_longer_format=bool(d["needs_longer_format"]), status=status)
            ctx.db.add(idea)
            ctx.db.flush()
            (proposed if status == "proposed" else archived).append(idea.id)
            past.append(idea.title)
            ctx.log("info", f"'{idea.title}': {total}/100 -> {status}")
        return StageResult(output={"proposed_idea_ids": proposed, "archived_idea_ids": archived, "skipped": skipped},
                           cost_usd=cost)
