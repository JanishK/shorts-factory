"""Agent 4: Scriptwriter.

Asks the LLM for three candidate scripts, checks each against fixed rules,
and keeps the best one. If none passes, it retries once with the specific
problems listed. If the story cannot fit the duration, the idea is flagged
for a longer format instead of being compressed into something misleading.

Rules (for the configured duration D seconds, at ~2.5 words/second):
  * word count between max(8, 1.7*D) and 2.5*D + 5   (8 s -> 14-25 words, 30 s -> 51-80)
  * hook (first sentence) of at most 12 words
  * no stock AI/YouTube filler phrases
  * every number in the script appears in a verified fact
  * 2-4 scenes up to 15 s, 3-5 up to 40 s, 4-6 beyond; a short script gets one lengthening pass
"""
from __future__ import annotations

import json
import re

from sqlalchemy import select

from app import learned
from app.config import get_settings
from app.llm import ClaudeClient, claude_for_agent, get_client
from app.models import ResearchRecord, Script, Video, VideoIdea
from app.orchestrator.base import BaseAgent, PermanentError, StageContext, StageResult, TransientError
from app.agents.research import numbers
from app.toolkit.hookscore import score_hook
from app.toolkit.storyplaybook import prompt_block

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
SCHEMA = {"type": "object", "properties": {"candidates": {"type": "array", "items": CANDIDATE, "minItems": 1}},
          "required": ["candidates"]}


def word_limits(duration_s: int) -> tuple[int, int]:
    return max(8, round(1.7 * duration_s)), round(WORDS_PER_SECOND * duration_s + 5)


def scene_limits(duration_s: int) -> tuple[int, int]:
    return (2, 4) if duration_s <= 15 else (3, 5) if duration_s <= 40 else (4, 6)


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
    hs = score_hook(c["hook"])
    if hs["score"] < 45:
        problems.append("weak hook: " + "; ".join(hs["notes"] or ["low score"]))
    low = text.lower()
    problems += [f"uses filler phrase '{b}'" for b in BANNED if b in low]
    unsupported = numbers(text) - numbers(facts_text)
    if unsupported:
        problems.append(f"numbers not in verified facts: {', '.join(sorted(unsupported))}")
    s_lo, s_hi = scene_limits(duration_s)
    if not s_lo <= len(c["scenes"]) <= s_hi:
        problems.append(f"{len(c['scenes'])} scenes (need {s_lo}-{s_hi})")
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
        duration = learned.effective_duration(ctx.settings)
        prefs = ctx.settings.get("learned_preferences") or {}
        lo, hi = word_limits(duration)
        facts = "\n".join(f"- {f['claim']}" for f in rec.verified_facts)
        # Small local models undershoot a word range and borrow years from memory, so
        # give them a concrete target and the exact numbers they may use.
        target = round(lo + 0.7 * (hi - lo))
        allowed = sorted(numbers(facts))
        scenes_n = "{}-{}".format(*scene_limits(duration))
        base_prompt = (
            f"Video idea: {idea.title}\nAngle: {idea.angle}\nVerified facts:\n{facts}\n\n"
            f"Write 2 different candidate scripts for a {duration}-second Short. Each script must be about "
            f"{target} spoken words in total (never fewer than {lo}, never more than {hi}); count them.\n"
            "Structure: hook (one short sentence that grabs attention immediately), body "
            f"({'1-2' if duration <= 15 else '3-5'} sentences telling the story with the key facts), "
            "payoff (a memorable final line). Also give an alternative hook, and "
            f"{scenes_n} scenes that split the narration with a one-line description of what the animation shows.\n"
            + (f"The only numbers or years you may write are: {', '.join(allowed)}. " if allowed else
               "Do not write any numbers or years. ")
            + "Any other number or year gets the script rejected.")
        base_prompt += prompt_block(idea.id) + "\n" + learned.hook_advice(prefs)
        if ctx.run.context.get("rework_reason"):
            base_prompt += f"\n\nPrevious attempt was rejected: {ctx.run.context['rework_reason']}"

        # Claude writes scripts when CLAUDE_AGENTS includes "scriptwriter", a key is set
        # and the budget allows; any Claude failure falls back to the local model.
        use_claude, why = claude_for_agent("scriptwriter", db, ctx.settings)
        client = ClaudeClient(get_settings()) if use_claude else get_client()
        if use_claude:
            ctx.log("info", f"writing with Claude ({client.model})")
        elif why != "not configured for Claude":
            ctx.log("info", f"writing with the local model: {why}")

        class _Fallback:  # same .json() interface, switches to the local model once on a Claude error
            def json(self_, db_, system, prompt_, schema, **kw):
                nonlocal client, use_claude
                try:
                    return client.json(db_, system, prompt_, schema, **kw)
                except (TransientError, PermanentError) as e:
                    if not use_claude:
                        raise
                    ctx.log("warn", f"Claude failed ({e}); using the local model instead")
                    client, use_claude = get_client(), False
                    return client.json(db_, system, prompt_, schema, **kw)

        llm = _Fallback()
        cost, prompt, problems_seen = 0, base_prompt, []
        for attempt in range(3):
            res = llm.json(db, SYSTEM, prompt, SCHEMA, use_cache=attempt == 0 and not ctx.run.context.get("rework_reason"))
            cost += res.cost_usd
            scored = [(check(c, facts, duration), c) for c in res.data["candidates"]]
            for i, (p, _) in enumerate(scored):
                ctx.log("info", f"candidate {i + 1}: {'passes' if not p else '; '.join(p)}")
            passing = [c for p, c in scored if not p]
            if passing:
                best = min(passing, key=lambda c: (-learned.hook_bonus(c["hook"], prefs), -score_hook(c["hook"])["score"], len(c["hook"].split())))
                best, extra = self._expand(ctx, llm, best, facts, duration, target)
                return self._save(ctx, idea, best, duration, cost + extra)
            problems_seen = [p for p, _ in scored] or [["the reply contained no candidate scripts"]]
            fixed, extra = self._lengthen_short(ctx, llm, scored, facts, duration, target)
            cost += extra
            if fixed:
                return self._save(ctx, idea, fixed, duration, cost)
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

    def _lengthen_short(self, ctx: StageContext, llm, scored: list, facts: str, duration: int, target: int):
        """Every draft failed, and the best one is only short: feed that draft back and ask the model to
        expand it to the target length (up to 2 tries), keeping it only if it then passes every rule."""
        def n(c): return len(" ".join(c[k] for k in ("hook", "body", "payoff")).split())
        shorts = [c for p, c in scored if any(x.startswith("too short") for x in p) and not any(x.startswith("too long") for x in p)]
        if not shorts:
            return None, 0
        draft, cost = max(shorts, key=n), 0
        for attempt in (1, 2):
            prompt = (f"Verified facts:\n{facts}\n\nThis {duration}-second Short script has only {n(draft)} spoken words; it "
                      f"must have about {target} (at least {word_limits(duration)[0]}). Rewrite it longer: add 3-4 sentences to the body "
                      "using facts from the list it does not use yet. The hook must be 12 words or fewer. Keep the payoff. "
                      f"Use only numbers from the facts.\n\nScript:\n{json.dumps(draft)}")
            try:
                res = llm.json(ctx.db, SYSTEM, prompt, SCHEMA)
            except Exception as e:  # noqa: BLE001
                ctx.log("warn", f"could not lengthen the short script: {e}")
                return None, cost
            cost += res.cost_usd
            cands = res.data["candidates"]
            ok = [c for c in cands if not check(c, facts, duration)]
            if ok:
                ctx.log("info", f"lengthened a short script to {n(ok[0])} words (try {attempt})")
                return ok[0], cost
            if cands:
                draft = max(cands, key=n)
        return None, cost

    def _expand(self, ctx: StageContext, llm, c: dict, facts: str, duration: int, target: int):
        """Small local models stop near the minimum length. If the chosen script is well
        short of the target, ask once for a longer version built only from the facts; keep
        it only if it still passes every rule and is longer."""
        words = len(" ".join(c[k] for k in ("hook", "body", "payoff")).split())
        if words >= 0.9 * target:
            return c, 0
        prompt = (f"Verified facts:\n{facts}\n\nThis {duration}-second Short script has {words} spoken words; it needs "
                  f"about {target}. Rewrite it to about {target} words by adding 2-3 sentences to the body that use "
                  "facts from the list it does not use yet. Keep the hook and the payoff. Use only numbers from the "
                  f"facts.\n\nScript:\n{json.dumps(c)}")
        try:
            res = llm.json(ctx.db, SYSTEM, prompt, SCHEMA)
        except Exception as e:  # noqa: BLE001 - the original script is still good
            ctx.log("warn", f"could not lengthen the script: {e}")
            return c, 0
        longer = [x for x in res.data["candidates"] if not check(x, facts, duration)]
        longer = [x for x in longer if len(" ".join(x[k] for k in ("hook", "body", "payoff")).split()) > words]
        if not longer:
            ctx.log("info", f"kept the {words}-word script (the longer version broke a rule)")
            return c, res.cost_usd
        best = max(longer, key=lambda x: len(" ".join(x[k] for k in ("hook", "body", "payoff")).split()))
        ctx.log("info", f"lengthened the script from {words} words")
        return best, res.cost_usd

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
