"""Agent 5: Animation Director.

Turns the script's scenes into a storyboard the renderer can draw: a layout
template, a short on-screen phrase, an icon, a camera move and a transition
per scene, in the channel's visual identity. Each scene is also cut into
beats (a phrase each, about 2-4 s spoken) with an action that matches what
the voice says at that moment (walk, money, time, ...; see app/media/beats.py).
One model call per video; if
the model is unavailable for the day (usage cap) or returns something
unusable, a rule-based plan is used instead so production never stalls.

On-screen text may only contain numbers that the narration says, so the
visuals cannot introduce a fact the research did not verify.
"""
from __future__ import annotations

import re

from app.agents._common import current_video, video_script
from app.agents.research import numbers
from app.llm import get_client
from app import learning
from app.media.beats import ACTION_HELP, ACTION_NAMES, plan_beats, split_spoken
from app.media.identity import CAMERAS, ICONS, STYLES, TEMPLATES, TRANSITIONS, identity
from app.models import AnimationScene, Storyboard, VideoIdea
from app.orchestrator.base import BaseAgent, BudgetExceeded, PermanentError, StageContext, StageResult
from app.sources.common import tokens

SYSTEM = (
    "You are the animation director for an original, animated educational Shorts channel. You plan simple, "
    "bold, readable motion graphics. On-screen text is short (2-5 words) and never adds facts or numbers "
    "that the narration does not say."
)
SCENE = {"type": "object", "properties": {
    "template": {"type": "string", "enum": list(TEMPLATES)},
    "emphasis": {"type": "string"},
    "number": {"type": "string"},
    "icon": {"type": "string", "enum": list(ICONS)},
    "camera": {"type": "string", "enum": list(CAMERAS)},
    "transition": {"type": "string", "enum": list(TRANSITIONS)},
    "beats": {"type": "array", "items": {"type": "string", "enum": list(ACTION_NAMES)}}},
    "required": ["template", "emphasis", "number", "icon", "camera", "transition", "beats"]}
SCHEMA = {"type": "object", "properties": {"style": {"type": "string", "enum": list(STYLES)},
                                           "scenes": {"type": "array", "items": SCENE}},
          "required": ["style", "scenes"]}

ICON_WORDS = {
    "planet": "planet space orbit earth mars jupiter saturn moon solar galaxy universe asteroid",
    "star": "star sun light shine bright supernova telescope",
    "atom": "atom molecule particle quantum physics chemistry element cell dna gene protein",
    "drop": "water ocean sea rain river ice lake liquid drink",
    "leaf": "plant tree leaf forest animal species nature life grow tardigrade insect bird fish",
    "bolt": "energy electric power lightning battery fast speed force heat",
    "clock": "time day days week weeks month months year years ago century hour hours minute minutes second age old history ancient",
    "heart": "heart body blood brain health human love",
    "eye": "see eye look vision watch colour color",
    "mountain": "mountain volcano rock earthquake land ground stone fossil",
    "wave": "sound wave wind air signal radio music vibration",
}


def _icon_for(text: str) -> str:
    toks = set(tokens(text))
    best = max(ICON_WORDS, key=lambda k: len(toks & set(ICON_WORDS[k].split())))
    return best if toks & set(ICON_WORDS[best].split()) else "question"


def _key_phrase(narration: str, limit: int = 4) -> str:
    words = [w.strip(".,!?;:\"'") for w in narration.split()]
    keep = [w for w in words if w and w.lower() not in {"the", "a", "an", "and", "of", "to", "is", "are", "it", "that",
                                                         "this", "in", "on", "for", "with", "can", "its", "was", "but", "so",
                                                         "then", "he", "she", "they", "it", "his", "her", "their", "now"}]
    return " ".join(keep[:limit])


def heuristic_plan(scenes: list[dict], spoken: list[str] | None = None) -> list[dict]:
    """spoken: the words really said in each scene (beats follow them); defaults to each scene's narration."""
    plan = []
    for i, s in enumerate(scenes):
        nums = sorted(numbers(s["narration"]), key=len, reverse=True)
        tpl = "big_number" if nums else ("title" if i == 0 else ("mascot" if i == len(scenes) - 1 else "icon"))
        plan.append({"beats": plan_beats(spoken[i] if spoken else s["narration"]), "template": tpl, "emphasis": _key_phrase(s["narration"]), "number": _number_as_said(s["narration"], nums),
                     "icon": _icon_for(s["narration"] + " " + s.get("visual", "")),
                     "camera": CAMERAS[(i + 1) % len(CAMERAS)], "transition": "pop" if i == 0 else TRANSITIONS[1 + i % 3]})
    return plan


def _number_as_said(narration: str, nums: list[str]) -> str:
    if not nums:
        return ""
    m = re.search(r"\d[\d,]*(?:\.\d+)?", narration)
    return m.group(0) if m else nums[0]


def sanitize(direction: dict, narration: str, fallback: dict, spoken: str | None = None) -> tuple[dict, list[str]]:
    """Keep the model's choices only where they are valid and truthful."""
    d, fixes = dict(fallback), []
    for key, allowed in (("template", TEMPLATES), ("icon", ICONS), ("camera", CAMERAS), ("transition", TRANSITIONS)):
        if direction.get(key) in allowed:
            d[key] = direction[key]
    if isinstance(direction.get("beats"), list):
        d["beats"] = plan_beats(spoken or narration, [str(a) for a in direction["beats"]])
    said = numbers(narration)
    emph = " ".join(str(direction.get("emphasis", "")).split()[:6])
    if emph and numbers(emph) <= said:
        d["emphasis"] = emph
    elif emph:
        fixes.append(f"on-screen text '{emph}' had a number the narration doesn't say")
    num = str(direction.get("number", "")).strip()
    if num and numbers(num) and numbers(num) <= said and len(num) <= 14:
        d["number"] = num
    if d["template"] == "big_number" and not d.get("number"):
        d["template"] = "icon"
    return d, fixes


class AnimationDirectorAgent(BaseAgent):
    key, name, phase = "animation_director", "Animation Director", 3
    description = "Plans each scene (layout, on-screen phrase, icon, camera, transition) in the channel's visual identity; on-screen numbers must come from the narration."
    requires, uses_llm, implemented = ("llm",), True, True

    def run(self, ctx: StageContext) -> StageResult:
        db = ctx.db
        video = current_video(ctx)
        script = video_script(ctx, video)
        scenes = script.scene_breakdown or []
        if not scenes:
            raise PermanentError("The script has no scenes")
        idea = db.get(VideoIdea, video.video_idea_id)
        # a scene's stored narration can be a summary: beats follow the words the voice will really say
        spoken = split_spoken(script.voiceover_text or "", [s["narration"] for s in scenes]) if script.voiceover_text else None
        fallback = heuristic_plan(scenes, spoken)
        style = ctx.settings["animation_style"]
        if style == "auto":
            # Keep the variant on a rework; otherwise a running style experiment picks it.
            style = video.animation_style or learning.assign(db, "animation_style") or "auto"
            if style != "auto":
                ctx.log("info", f"style experiment: this video uses {style}")
        cost, source = 0, "model"
        listing = "\n".join(f"{i + 1}. narration: {s['narration']}\n   visual idea: {s.get('visual', '')}\n   beats:\n"
                            + "\n".join(f"     {chr(97 + k)}) {b['text']}" for k, b in enumerate(fallback[i]["beats"]))
                            for i, s in enumerate(scenes))
        prompt = (f"Video: {idea.title if idea else script.hook}\nScenes:\n{listing}\n\n"
                  f"Return exactly {len(scenes)} scene directions in order, and the best overall style.\n"
                  "Templates: title (big headline + icon), big_number (a number from the narration counts up), "
                  "icon (one large icon + phrase), mascot (our round mascot Dot with a speech bubble).\n"
                  "emphasis: 2-5 words shown on screen. number: a number exactly as the narration says it, or empty.\n"
                  "beats: one action per beat of that scene, in order, showing what the words describe at that moment. "
                  f"Actions: {ACTION_HELP}.")
        try:
            res = get_client().json(db, SYSTEM, prompt, SCHEMA)
            cost = res.cost_usd
            directions = res.data["scenes"]
            if len(directions) != len(scenes):
                ctx.log("warn", f"model returned {len(directions)} scenes for {len(scenes)}; filling gaps with rules")
            if style == "auto":
                style = res.data["style"]
        except BudgetExceeded as e:
            ctx.log("warn", f"{e}; using the rule-based plan (no model call)")
            directions, source = [], "rules"
        if style not in STYLES:
            style = STYLES[video.id % len(STYLES)]

        plan = []
        for i, s in enumerate(scenes):
            d, fixes = sanitize(directions[i] if i < len(directions) else {}, s["narration"], fallback[i],
                                spoken[i] if spoken else None)
            for f in fixes:
                ctx.log("warn", f"scene {i + 1}: {f}; used a phrase from the narration instead")
            plan.append(d)

        sb = Storyboard(script_id=script.id, animation_style=style, visual_identity=identity(style))
        db.add(sb)
        db.flush()
        for i, (s, d) in enumerate(zip(scenes, plan)):
            db.add(AnimationScene(storyboard_id=sb.id, order=i, start_s=s.get("start_s", 0), end_s=s.get("end_s", 0),
                                  narration_segment=s["narration"], visual_description=s.get("visual", ""), direction=d))
        video.storyboard_id, video.animation_style = sb.id, style
        db.flush()
        n_beats = sum(len(d.get("beats") or []) for d in plan)
        acts = sorted({b["action"] for d in plan for b in d.get("beats") or []})
        ctx.log("info", f"storyboard {sb.id}: {len(plan)} scenes, {n_beats} beats ({', '.join(acts)}), style {style} ({source})")
        return StageResult(output={"storyboard_id": sb.id, "style": style, "plan_source": source}, cost_usd=cost)
