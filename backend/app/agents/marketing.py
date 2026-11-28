"""Agent 10: Organic Marketing.

Drafts promotion posts for you to review and post yourself: a caption per
platform, matching communities with a summary of their self-promotion rules,
suggested posting times relative to the YouTube slot, and tracking links.
It never posts, comments, votes, follows or messages anyone.
"""
from __future__ import annotations

import re
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

from sqlalchemy import delete

from app.agents._common import current_video, video_script
from app.agents.publisher import next_slot
from app.agents.research import numbers
from app.agents.seo import CLICKBAIT
from app.config import get_settings
from app.llm import get_client
from app.models import SocialPromotion, VideoIdea
from app.orchestrator.base import BaseAgent, BudgetExceeded, StageContext, StageResult, TransientError
from app.sources import reddit
from app.sources.common import tokens

LINK = "{link}"  # replaced with the YouTube URL once the video is uploaded
LIMITS = {"tiktok": 150, "instagram": 300, "x": 230, "reddit": 280}
OFFSETS = {"tiktok": timedelta(hours=1), "instagram": timedelta(hours=2), "x": timedelta(minutes=30),
           "reddit": timedelta(hours=20)}
ENGAGEMENT_BAIT = ("like and subscribe", "smash that", "comment below if", "tag a friend", "share this with",
                   "follow for follow", "f4f", "sub4sub")
# Communities by subject. Most large communities restrict self-promotion; the
# drafts say so instead of encouraging rule-breaking.
COMMUNITIES = {
    "space": ["space", "Astronomy"], "astronomy": ["Astronomy", "space"], "planet": ["space", "Astronomy"],
    "animal": ["biology", "natureismetal"], "biology": ["biology"], "species": ["biology"], "tardigrade": ["biology", "microbiology"],
    "ocean": ["oceans", "marinebiology"], "physics": ["Physics", "AskPhysics"], "chemistry": ["chemistry"],
    "history": ["history"], "ancient": ["ArtefactPorn", "history"], "earth": ["geology", "EarthScience"],
    "volcano": ["geology", "volcanoes"], "brain": ["neuroscience"], "body": ["biology"],
}
CREATOR_SPACES = ["NewTubers"]

SYSTEM = ("You write short, honest social captions that invite people to watch an educational Short. No clickbait, "
          "no engagement bait, no facts beyond the script.")
SCHEMA = {"type": "object", "properties": {"tiktok": {"type": "string"}, "instagram": {"type": "string"},
                                           "x": {"type": "string"}, "reddit_title": {"type": "string"}},
          "required": ["tiktok", "instagram", "x", "reddit_title"]}


def clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0]
    return cut.rstrip(",;:") + "…"


def caption_ok(text: str, said: set[str]) -> bool:
    low = text.lower()
    return bool(text.strip()) and not (numbers(text) - said) and not any(b in low for b in (*CLICKBAIT, *ENGAGEMENT_BAIT))


def tracking_link(url: str, platform: str, video_id: int) -> str:
    sep = "&" if "?" in url else "?"
    return url + sep + urlencode({"utm_source": platform, "utm_medium": "social", "utm_campaign": f"short_{video_id}"})


def pick_communities(text: str, limit: int = 3) -> list[str]:
    toks = set(tokens(text))
    found = []
    for key, subs in COMMUNITIES.items():
        if key in toks or f"{key}s" in toks:
            found += subs
    return list(dict.fromkeys(found))[:limit]


def square_cut(src: str, out: Path, ffmpeg: str) -> Path:
    """1080x1080 version: the vertical video over a blurred, zoomed copy of itself."""
    vf = ("[0:v]scale=1080:1080:force_original_aspect_ratio=increase,crop=1080:1080,boxblur=30:2[bg];"
          "[0:v]scale=-2:1080[fg];[bg][fg]overlay=(W-w)/2:0")
    r = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", src, "-filter_complex", vf, "-c:v", "libx264",
                        "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
                        str(out)], capture_output=True, text=True)
    if r.returncode != 0:
        raise TransientError(f"square cut failed: {r.stderr[-200:]}")
    return out


def schedule_promotions(db, video, base: datetime | None, url: str | None) -> None:
    """Called again by the publisher once the real slot and URL are known."""
    for p in db.query(SocialPromotion).filter(SocialPromotion.video_id == video.id, SocialPromotion.status == "draft"):
        if base:
            p.suggested_post_at = base + OFFSETS.get(p.platform, timedelta(hours=1))
        if url:
            p.referral_url = tracking_link(url, p.platform, video.id)
            p.caption = p.caption.replace(LINK, p.referral_url)


class MarketingAgent(BaseAgent):
    key, name, phase = "marketing", "Organic Marketing", 5
    description = "Drafts platform-specific captions, finds relevant communities with their self-promotion rules and proposes a posting schedule. Never posts or engages automatically."
    requires, uses_llm, implemented = ("llm",), True, True

    def run(self, ctx: StageContext) -> StageResult:
        db, cfg = ctx.db, get_settings()
        video = current_video(ctx)
        script = video_script(ctx, video)
        idea = db.get(VideoIdea, video.video_idea_id)
        said = numbers(script.voiceover_text)
        title = video.chosen_title or (idea.title if idea else script.hook)
        tags = [h for h in (video.hashtags or []) if h.lower() != "#shorts"][:3]
        platforms = [p for p in ctx.settings["marketing_platforms"] if p in LIMITS]

        prompt = (f"Video title: {title}\nScript: {script.voiceover_text}\n\nWrite: a TikTok caption (max 120 chars), an "
                  "Instagram Reels caption (1-2 sentences), an X post (max 200 chars, it will get a link added), and a "
                  "plain, descriptive Reddit post title (no hype).")
        cost, source = 0, "model"
        try:
            res = get_client().json(db, SYSTEM, prompt, SCHEMA)
            data, cost = res.data, res.cost_usd
        except BudgetExceeded as e:
            ctx.log("warn", f"{e}; drafting captions from the title instead")
            data, source = {}, "rules"
        fallback = {"tiktok": title, "instagram": f"{title}. {script.payoff}", "x": title, "reddit_title": title}
        texts = {}
        for k in ("tiktok", "instagram", "x", "reddit_title"):
            t = str(data.get(k, "")).strip()
            if not caption_ok(t, said):
                if t:
                    ctx.log("warn", f"{k} caption rejected (clickbait, engagement bait or unsupported number)")
                t = fallback[k]
            texts[k] = t

        db.execute(delete(SocialPromotion).where(SocialPromotion.video_id == video.id, SocialPromotion.status == "draft"))
        hashtag_str = " ".join(["#Shorts", *tags])
        rows: list[SocialPromotion] = []
        if "tiktok" in platforms:
            rows.append(SocialPromotion(video_id=video.id, platform="tiktok", status="draft",
                                        caption=f"{clip(texts['tiktok'], LIMITS['tiktok'])} {' '.join(tags)}".strip(),
                                        notes="Upload the same MP4 natively in the TikTok app and turn on the AI-generated content label if TikTok asks."))
        if "instagram" in platforms:
            rows.append(SocialPromotion(video_id=video.id, platform="instagram", status="draft",
                                        caption=f"{clip(texts['instagram'], LIMITS['instagram'])}\n\nFull channel: link in bio\n{' '.join(tags)}".strip(),
                                        notes="Post as a Reel. Instagram doesn't make links in captions clickable."))
        if "x" in platforms:
            rows.append(SocialPromotion(video_id=video.id, platform="x", status="draft",
                                        caption=f"{clip(texts['x'], LIMITS['x'])} {LINK}",
                                        notes="Attach the video file for better reach, or post the link."))
        if "reddit" in platforms:
            subs = pick_communities(f"{title} {script.voiceover_text}")
            for sub in [*subs, *CREATOR_SPACES]:
                notes = self._rules_note(ctx, sub)
                rows.append(SocialPromotion(video_id=video.id, platform="reddit", community=f"r/{sub}", status="draft",
                                            caption=clip(texts["reddit_title"], LIMITS["reddit"]), notes=notes))
        cut = None
        if ctx.settings["marketing_square_cut"] and video.file_path and Path(video.file_path).exists():
            cut = square_cut(video.file_path, Path(video.file_path).with_name("square.mp4"), cfg.ffmpeg_binary)
            for r in rows:
                if r.platform == "x":
                    r.asset_path = str(cut)
        for r in rows:
            db.add(r)
        db.flush()
        base = next_slot(db, ctx.settings) if ctx.settings["schedule_uploads"] else datetime.now(UTC)
        schedule_promotions(db, video, base, None)
        ctx.log("info", f"{len(rows)} promotion drafts ({source}); nothing is posted automatically")
        return StageResult(output={"drafts": len(rows), "source": source, "square_cut": str(cut) if cut else None},
                           cost_usd=cost)

    def _rules_note(self, ctx: StageContext, sub: str) -> str:
        if sub in CREATOR_SPACES:
            return ("Creator community: promotion is allowed only in its designated threads. "
                    "Read the pinned posts first.")
        if not reddit.configured():
            return ("Rules not checked (Reddit not connected). Most large communities forbid self-promotion: "
                    "read the sidebar rules before posting, and only share where it is welcome.")
        try:
            restricted = reddit.promo_restricted(reddit.rules(sub))
        except TransientError as e:
            return f"Could not read the rules ({e}). Check them before posting."
        if restricted:
            return ("Self-promotion is restricted here (rules: " + "; ".join(restricted)[:200] +
                    "). Don't post your video; join discussions instead.")
        return "No self-promotion rule found in the posted rules. Still read the sidebar, and post only if it fits."
