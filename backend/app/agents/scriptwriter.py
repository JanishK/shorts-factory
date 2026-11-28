"""Agent 4: Scriptwriter.

Asks the LLM for three candidate scripts, checks each against fixed rules,
and keeps the best one. If none passes, it retries once with the specific
problems listed. If the story cannot fit the duration, the idea is flagged
for a longer format instead of being compressed into something misleading.

Rules (for the configured duration D seconds, at ~2.5 words/second):
  * word count between max(8, 1.2*D) and 2.5*D + 5   (8 s -> 10-25 words)
  * hook (first sentence) of at most 12 words
  * no stock AI/YouTube filler phrases
  * every number in the script appears in a verified fact
  * 2-4 scenes
"""
from __future__ import annotations

import re

from sqlalchemy import select

from app.llm import get_client
from app.models import ResearchRecord, Script, Video, VideoIdea
from app.orchestrator.base import BaseAgent, PermanentError, StageContext, StageResult
from app.agents.research import numbers

WORDS_PER_SECOND = 2.5
BANNED = ("did you know", "in today's video", "let's dive", "dive into", "buckle up", "mind-blowing", "mind blowing",
          "you won't believe", "fascinating world", "delve", "ever wondered", "stay tuned", "like and subscribe",
          "smash that", "game-changer", "unlock the secrets", "journey")

SYSTEM = (
    "You write scripts for an original animated YouTube Shorts channel. Style: plain, conversational, confident, "
    "specific. No filler, no introductions, no questions like 'did you know'. Every sentence earns its place. "
    "Only use the verified facts given; do not add numbers or facts that are not in them."
)

SCENE = {"type": "object", "properties": {"narration": {"type": "string"}, "visual": {"type": "string"}},
         "required": ["narration", "visual"]}
CANDIDATE = {"type": "object", "properties": {
    "hook": {"type": "string"}, "body": {"type": "string"}, "payoff": {"type": "string"},
    "alt_hook": {"type": "string"}, "scenes": {"type": "array", "items": SCENE}},
    "required": ["hook", "body", "payoff", "alt_hook", "scenes"]}
SCHEMA = {"type": "object", "properties": {"candidates": {"type": "array", "items": CANDIDATE}}, "required": ["candidates"]}


def word_limits(duration_s: int) -> tuple[int, int]:
    return max(8, round(1.2 * duration_s)), round(WORDS_PER_SECOND * duration_s + 5)


def check(c: dict, facts_text: str, duration_s: int) -> list[str]:
    """Return a list of rule violations (empty = passes)."""
    text = " ".join(c[k].strip() for k in ("hook", "body", "payoff"))
    words = len(text.split())
    lo, hi = word_limits(duration_s)
    problems = []
    if words < lo:
        problems.append(f"too short ({words} words, need {lo}-{hi})")
    if words > hi:
        problems.append(f"too long ({words} words, need {lo}-{hi})")
    if len(c["hook"].split()) > 12:
        problems.append("hook longer than 12 words")
    low = text.lower()
    problems += [f"uses filler phrase '{b}'" for b in BANNED if b in low]
    unsupported = numbers(text) - numbers(facts_text)
    if unsupported:
        problems.append(f"numbers not in verified facts: {', '.join(sorted(unsupported))}")
    if not 2 <= len(c["scenes"]) <= 4:
        problems.append(f"{len(c['scenes'])} scenes (need 2-4)")
    return problems


class ScriptwriterAgent(BaseAgent):
    key, name, phase = "scriptwriter", "Scriptwriter", 2
    description = "Writes 3 hook / fact / payoff candidates, checks length, filler and fact traceability, and keeps the best; flags topics needing a longer format."
    requires, uses_llm, implemented = ("llm",), True, True

    def run(self, ctx: StageContext) -> StageResult:
        db = ctx.db
        idea = db.get(VideoIdea, ctx.run.video_idea_id)
        if idea is None:
            raise PermanentError("Production run has no video idea")
        rec = db.get(ResearchRecord, idea.research_record_id) if idea.research_record_id else None
        if rec is None or not rec.verified_facts:
            raise PermanentError("No research record with verified facts: factual videos need one")
        duration = ctx.settings["video_duration_seconds"]
        lo, hi = word_limits(duration)
        facts = "\n".join(f"- {f['claim']}" for f in rec.verified_facts)
        base_prompt = (
            f"Video idea: {idea.title}\nAngle: {idea.angle}\nVerified facts:\n{facts}\n\n"
            f"Write 3 different candidate scripts for a {duration}-second Short ({lo}-{hi} spoken words in total).\n"
            "Structure: hook (one short sentence that grabs attention immediately), body (the key fact), "
            "payoff (a memorable final line). Also give an alternative hook, and 2-4 scenes that split the "
            "narration with a one-line description of what the animation shows.")
        if ctx.run.context.get("rework_reason"):
            base_prompt += f"\n\nPrevious attempt was rejected: {ctx.run.context['rework_reason']}"

        llm = get_client()
        cost, prompt, problems_seen = 0, base_prompt, []
        for attempt in range(2):
            res = llm.json(db, SYSTEM, prompt, SCHEMA, use_cache=attempt == 0 and not ctx.run.context.get("rework_reason"))
            cost += res.cost_usd
            scored = [(check(c, facts, duration), c) for c in res.data["candidates"]]
            for i, (p, _) in enumerate(scored):
                ctx.log("info", f"candidate {i + 1}: {'passes' if not p else '; '.join(p)}")
            passing = [c for p, c in scored if not p]
            if passing:
                best = min(passing, key=lambda c: len(c["hook"].split()))
                return self._save(ctx, idea, best, duration, cost)
            problems_seen = [p for p, _ in scored]
            listed = "\n".join(f"- candidate {i + 1}: {'; '.join(p)}" for i, p in enumerate(problems_seen))
            prompt = base_prompt + f"\n\nThe previous candidates broke these rules:\n{listed}\nFix them."

        if problems_seen and all(any(x.startswith("too long") for x in p) for p in problems_seen):
            # Saved in its own transaction: the engine rolls back this stage's
            # session on failure, but the flag must survive for the operator.
            from app.db import SessionLocal
            with SessionLocal() as s:
                s.query(VideoIdea).filter(VideoIdea.id == idea.id).update({"needs_longer_format": True})
                s.commit()
            raise PermanentError(f"The story does not fit {duration} seconds; idea flagged for a longer format")
        raise PermanentError("No candidate passed the script rules after a retry: " +
                             " | ".join("; ".join(p) for p in problems_seen))

    def _save(self, ctx: StageContext, idea: VideoIdea, c: dict, duration: int, cost) -> StageResult:
        db = ctx.db
        vo = " ".join(c[k].strip() for k in ("hook", "body", "payoff"))
        words = len(vo.split())
        latest = db.scalar(select(Script.version).where(Script.video_idea_id == idea.id).order_by(Script.version.desc()).limit(1))
        db.query(Script).filter(Script.video_idea_id == idea.id).update({"is_current": False})
        est = round(words / WORDS_PER_SECOND, 1)
        t, scenes = 0.0, []
        total_words = max(1, sum(len(s["narration"].split()) for s in c["scenes"]))
        for s in c["scenes"]:
            span = round(est * len(s["narration"].split()) / total_words, 2)
            scenes.append({"narration": s["narration"], "visual": s["visual"], "start_s": round(t, 2), "end_s": round(t + span, 2)})
            t += span
        script = Script(video_idea_id=idea.id, version=(latest or 0) + 1, hook=c["hook"].strip(),
                        alt_hook=c["alt_hook"].strip(), body=c["body"].strip(), payoff=c["payoff"].strip(),
                        voiceover_text=vo, scene_breakdown=scenes, word_count=words, est_duration_s=est, is_current=True)
        db.add(script)
        db.flush()
        # A draft video row makes the script reviewable in Video Studio straight away.
        video = db.get(Video, ctx.run.video_id) if ctx.run.video_id else None
        if video is None:
            video = Video(video_idea_id=idea.id, status="draft", duration_s=est)
            db.add(video)
            db.flush()
            ctx.run.video_id = video.id
        video.script_id = script.id
        ctx.log("info", f"script v{script.version}: {words} words, ~{est}s")
        return StageResult(output={"script_id": script.id, "video_id": video.id, "words": words}, cost_usd=cost)
