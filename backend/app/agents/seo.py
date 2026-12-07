"""Agent 9: SEO & Metadata.

Writes three accurate titles, a short description, hashtags and keywords
with one model call, then checks them: no clickbait phrases, no shouting,
no numbers the script does not say, length limits. The description gets
the research sources, credits required by asset licences and a note that
the narration is computer-generated, added by code rather than the model.
"""
from __future__ import annotations

import re

from app.agents._common import current_video, video_script
from app.agents.research import numbers
from app.learned import title_bonus
from app.llm import get_client
from app.models import ResearchRecord, ResearchSource, Video, VideoIdea
from app.orchestrator.base import BaseAgent, BudgetExceeded, StageContext, StageResult
from app.sources.common import tokens
from app.toolkit.packaging import lint_package

CLICKBAIT = ("you won't believe", "shocking", "insane", "gone wrong", "must see", "must watch", "jaw-dropping",
             "mind-blowing", "mind blowing", "what happens next", "secret they", "doctors hate", "omg", "!!!", "???")
TITLE_MAX, TAGS_MAX_CHARS = 70, 400
SYSTEM = ("You write YouTube metadata for an original educational Shorts channel. Titles are accurate, specific and "
          "curious, never clickbait, never ALL CAPS, and only use facts from the script.")
SCHEMA = {"type": "object", "properties": {
    "titles": {"type": "array", "items": {"type": "string"}},
    "summary": {"type": "string"},
    "hashtags": {"type": "array", "items": {"type": "string"}},
    "keywords": {"type": "array", "items": {"type": "string"}}},
    "required": ["titles", "summary", "hashtags", "keywords"]}


def title_problems(title: str, said: set[str]) -> list[str]:
    p = []
    low = title.lower()
    if not title.strip():
        return ["empty"]
    if len(title) > TITLE_MAX:
        p.append(f"longer than {TITLE_MAX} characters")
    p += [f"clickbait phrase '{c}'" for c in CLICKBAIT if c in low]
    if sum(1 for w in re.findall(r"[A-Za-z]{3,}", title) if w.isupper()) > 1:
        p.append("shouting (ALL CAPS)")
    if numbers(title) - said:
        p.append("number not in the script")
    if len(re.findall(r"[^\w\s,.:;'\"!?()&-]", title)) > 1:
        p.append("too many emoji/symbols")
    return p


def clean_tag(t: str) -> str:
    return re.sub(r"[^\w\s'-]", "", t).strip().lower()[:30]


def clean_hashtag(h: str) -> str:
    h = re.sub(r"[^\w]", "", h.lstrip("#"))
    return f"#{h}" if h else ""


def build_description(summary: str, hashtags: list[str], sources: list[ResearchSource], assets: list[dict]) -> str:
    parts = [summary.strip()]
    if sources:
        parts.append("Sources:\n" + "\n".join(f"- {s.title or s.publisher}: {s.url}" for s in sources))
    credits = [f"Music: {a['attribution']} ({a.get('license', '')})" if a.get("kind") == "music" else a["attribution"]
               for a in assets if a.get("attribution")]
    if credits:
        parts.append("Credits: " + "; ".join(dict.fromkeys(credits)))
    parts.append("Animated with original artwork. Narration is computer-generated.")
    parts.append(" ".join(hashtags))
    return "\n\n".join(p for p in parts if p)


class SeoAgent(BaseAgent):
    key, name, phase = "seo", "SEO & Metadata", 4
    description = "Writes three accurate titles, a description with sources and credits, hashtags and keywords; rejects clickbait, shouting and numbers the script doesn't say."
    requires, uses_llm, implemented = ("llm",), True, True

    def run(self, ctx: StageContext) -> StageResult:
        db = ctx.db
        video = current_video(ctx)
        script = video_script(ctx, video)
        idea = db.get(VideoIdea, video.video_idea_id)
        rec = db.get(ResearchRecord, idea.research_record_id) if idea and idea.research_record_id else None
        said = numbers(script.voiceover_text)
        prompt = (f"Script: {script.voiceover_text}\nIdea: {idea.title if idea else ''}\n\n"
                  f"Return 3 different titles (max {TITLE_MAX} characters), a 1-2 sentence description summary, "
                  "3-5 hashtags and 5-10 search keywords.")
        cost, source = 0, "model"
        try:
            res = get_client().json(db, SYSTEM, prompt, SCHEMA)
            data, cost = res.data, res.cost_usd
        except BudgetExceeded as e:
            ctx.log("warn", f"{e}; writing metadata from the idea and script instead")
            data, source = {"titles": [], "summary": script.body, "hashtags": [], "keywords": []}, "rules"

        titles = []
        for t in data["titles"]:
            t = t.strip().strip('"')
            probs = title_problems(t, said)
            if probs:
                ctx.log("warn", f"title rejected ({'; '.join(probs)}): {t}")
            elif t not in titles:
                titles.append(t)
        for fallback in (idea.title if idea else "", script.hook.rstrip(".")):
            if len(titles) < 3 and fallback and not title_problems(fallback, said) and fallback not in titles:
                titles.append(fallback)
        if not titles:
            titles = [script.hook[:TITLE_MAX]]
        # Order by what has earned more views on this channel (stable: no data = unchanged).
        prefs = ctx.settings.get("learned_preferences") or {}
        titles.sort(key=lambda t: (-title_bonus(t, prefs), len(lint_package(t))))
        # A 3D remake must not go out under the exact title of the original upload.
        orig = db.get(Video, (ctx.run.context or {}).get("remake_of") or 0) if (ctx.run.context or {}).get("remake_of") else None
        if orig is not None and orig.chosen_title:
            titles.sort(key=lambda t: t.strip().lower() == orig.chosen_title.strip().lower())
            if titles[0].strip().lower() == orig.chosen_title.strip().lower():
                suffix = " (3D)"
                titles[0] = titles[0][:TITLE_MAX - len(suffix)].rstrip() + suffix
        for note in lint_package(titles[0]):
            ctx.log("info", f"title note: {note}")

        summary = data["summary"].strip()
        if numbers(summary) - said or any(c in summary.lower() for c in CLICKBAIT):
            ctx.log("warn", "description summary had unsupported numbers or clickbait; using the script body")
            summary = script.body
        tags = [clean_hashtag(h) for h in data["hashtags"]]
        hashtags = list(dict.fromkeys(["#Shorts", *[h for h in tags if h and h.lower() != "#shorts"]]))[:5]
        kws, total = [], 0
        for k in [*data["keywords"], *tokens(idea.title if idea else "")]:
            k = clean_tag(k)
            if k and k not in kws and total + len(k) + 1 <= TAGS_MAX_CHARS and len(kws) < 12:
                kws.append(k)
                total += len(k) + 1

        sources = []
        if rec:
            srcs = db.query(ResearchSource).filter(ResearchSource.research_record_id == rec.id).all()
            order = {"high": 0, "medium": 1, "unknown": 2}
            sources = sorted(srcs, key=lambda s: order.get(s.reliability, 3))[:3]
        video.titles, video.chosen_title = titles[:3], titles[0]
        video.description = build_description(summary, hashtags, sources, video.assets or [])
        video.hashtags, video.keywords = hashtags, kws
        video.synthetic_disclosure = bool(ctx.settings["synthetic_disclosure"])
        ctx.log("info", f"{len(video.titles)} titles, {len(hashtags)} hashtags, {len(kws)} keywords ({source})")
        return StageResult(output={"titles": video.titles, "source": source}, cost_usd=cost)
