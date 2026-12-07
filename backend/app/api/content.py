from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app import audit
from app.api.deps import ACTOR, DB
from app.api.serializers import row, run as run_json
from app.models import (
    AnimationScene, PipelineRun, PublishingRecord, ResearchRecord, Script, SocialPromotion,
    Storyboard, TrendingTopic, Video, VideoAnalytics, VideoIdea, Voiceover,
)
from app.agents.research import numbers
from app.config import get_settings
from app.media.identity import CAMERAS, ICONS, TEMPLATES, TRANSITIONS
from app.orchestrator import engine

router = APIRouter(tags=["content"])

WORDS_PER_SECOND = 2.5  # conversational narration pace used for duration estimates


class Decision(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    note: str | None = None


# ----------------------------- Topics & ideas ------------------------------ #
@router.get("/topics")
def list_topics(db: DB, limit: int = 100, decision: str | None = None):
    q = select(TrendingTopic)
    if decision:
        q = q.where(TrendingTopic.decision == decision)
    rows = db.scalars(q.order_by(TrendingTopic.last_seen_at.desc()).limit(min(limit, 500))).all()
    ideas = {}
    if rows:
        for i in db.scalars(select(VideoIdea).where(VideoIdea.topic_id.in_([t.id for t in rows]))):
            ideas.setdefault(i.topic_id, []).append(row(i))
    return [{**row(t, "raw"), "ideas": ideas.get(t.id, [])} for t in rows]


@router.post("/topics/{topic_id}/decision")
def decide_topic(topic_id: int, body: Decision, db: DB):
    t = db.get(TrendingTopic, topic_id)
    if t is None:
        raise HTTPException(404, "Topic not found")
    t.decision = body.decision
    audit.record(db, ACTOR, f"topic.{body.decision}", "trending_topic", t.id, note=body.note)
    db.commit()
    return row(t, "raw")


@router.get("/topics/{topic_id}/research")
def topic_research(topic_id: int, db: DB):
    recs = db.scalars(select(ResearchRecord).where(ResearchRecord.topic_id == topic_id)).all()
    return [{**row(r), "sources": [row(s) for s in r.sources]} for r in recs]


@router.get("/ideas")
def list_ideas(db: DB, status: str | None = None, limit: int = 100):
    q = select(VideoIdea)
    if status:
        q = q.where(VideoIdea.status == status)
    rows = db.scalars(q.order_by(VideoIdea.score_total.desc().nullslast(), VideoIdea.id.desc()).limit(limit)).all()
    return [{**row(i), "topic_title": i.topic.title} for i in rows]


@router.post("/ideas/{idea_id}/decision")
def decide_idea(idea_id: int, body: Decision, db: DB):
    i = db.get(VideoIdea, idea_id)
    if i is None:
        raise HTTPException(404, "Idea not found")
    if i.status not in ("proposed", "approved", "rejected"):
        raise HTTPException(409, f"Idea is already {i.status}")
    i.status = body.decision
    audit.record(db, ACTOR, f"idea.{body.decision}", "video_idea", i.id, note=body.note)
    db.commit()
    return row(i)


# --------------------------------- Videos ---------------------------------- #
@router.get("/videos")
def list_videos(db: DB, status: str | None = None, limit: int = 100):
    q = select(Video)
    if status:
        q = q.where(Video.status == status)
    rows = db.scalars(q.order_by(Video.id.desc()).limit(limit)).all()
    return [{**row(v), "idea_title": v.idea.title} for v in rows]


@router.get("/videos/{video_id}")
def video_detail(video_id: int, db: DB):
    """Full trace: topic -> research -> idea -> scripts -> storyboard -> voiceover -> runs -> publishing -> analytics."""
    v = db.get(Video, video_id)
    if v is None:
        raise HTTPException(404, "Video not found")
    idea = v.idea
    storyboard = db.get(Storyboard, v.storyboard_id) if v.storyboard_id else None
    research = db.get(ResearchRecord, idea.research_record_id) if idea.research_record_id else None
    runs = db.scalars(select(PipelineRun).where(or_(PipelineRun.video_id == v.id,
                                                    PipelineRun.video_idea_id == idea.id))).all()
    return {
        "video": row(v),
        "topic": row(idea.topic, "raw"),
        "idea": row(idea),
        "research": {**row(research), "sources": [row(s) for s in research.sources]} if research else None,
        "scripts": [row(s) for s in db.scalars(select(Script).where(Script.video_idea_id == idea.id).order_by(Script.version.desc()))],
        "storyboard": {**row(storyboard), "scenes": [row(s) for s in storyboard.scenes]} if storyboard else None,
        "voiceover": row(db.get(Voiceover, v.voiceover_id)) if v.voiceover_id else None,
        "runs": [run_json(r) for r in runs],
        "publishing": [row(p) for p in db.scalars(select(PublishingRecord).where(PublishingRecord.video_id == v.id))],
        "promotions": [row(p) for p in db.scalars(select(SocialPromotion).where(SocialPromotion.video_id == v.id))],
        "analytics": [row(a) for a in db.scalars(select(VideoAnalytics).where(VideoAnalytics.video_id == v.id))],
    }


@router.post("/videos/{video_id}/decision")
def decide_video(video_id: int, body: Decision, db: DB):
    v = db.get(Video, video_id)
    if v is None:
        raise HTTPException(404, "Video not found")
    if v.status != "awaiting_approval":
        raise HTTPException(409, f"Video is {v.status}, not awaiting approval")
    run = db.scalar(select(PipelineRun).where(PipelineRun.video_id == v.id,
                                              PipelineRun.status == "awaiting_approval"))
    if body.decision == "approved":
        v.status, v.approved_at = "approved", engine.utcnow()
        if run:
            try:
                engine.approve_publishing(db, run.id, ACTOR)
            except engine.PipelineError as e:
                db.rollback()
                raise HTTPException(409, str(e)) from e
    else:
        v.status = "rejected"
        if run:
            engine.cancel_run(db, run.id, ACTOR)
    audit.record(db, ACTOR, f"video.{body.decision}", "video", v.id, note=body.note)
    db.commit()
    return row(v)


class BatchPublish(BaseModel):
    video_ids: list[int] | None = None       # default: every video waiting for approval
    channel_ids: list[int] | None = None     # default: every connected, enabled channel


@router.post("/videos/publish-batch")
def publish_batch(body: BatchPublish, db: DB):
    """Approve many videos at once and spread them over the connected channels.

    Videos are dealt out round-robin (each video goes to exactly one channel, never the same video
    to several). The publisher then gives each its slot, honouring each channel's own slots and daily
    cap and the shared YouTube upload quota; whatever the quota cannot take today waits and retries.
    """
    from app import youtube
    chans = [c for c in youtube.connected_channels(db, only_enabled=True)
             if body.channel_ids is None or c.id in body.channel_ids]
    if not chans:
        raise HTTPException(409, "No connected, enabled channel to publish to. Connect one in Settings.")
    q = select(Video).where(Video.status == "awaiting_approval").order_by(Video.id)
    if body.video_ids is not None:
        q = q.where(Video.id.in_(body.video_ids))
    approved, skipped = [], []
    # Start dealing from the channel with the least queued, so repeated batches stay balanced.
    load = {c.id: db.scalar(select(func.count()).select_from(Video).where(
        Video.channel_id == c.id, Video.scheduled_for > engine.utcnow())) or 0 for c in chans}
    for v in db.scalars(q):
        run = db.scalar(select(PipelineRun).where(PipelineRun.video_id == v.id, PipelineRun.status == "awaiting_approval"))
        target = min(chans, key=lambda c: (load[c.id], c.id))
        try:
            v.status, v.approved_at, v.channel_id = "approved", engine.utcnow(), target.id
            if run:
                engine.approve_publishing(db, run.id, ACTOR)
        except engine.PipelineError as e:
            db.rollback()
            skipped.append({"video_id": v.id, "reason": str(e)})
            continue
        load[target.id] += 1
        approved.append({"video_id": v.id, "channel_id": target.id, "channel": target.name})
        audit.record(db, ACTOR, "video.approved", "video", v.id, note=f"batch, channel {target.name}")
    db.commit()
    left = max(0, youtube.DAILY_QUOTA - youtube.quota_used_today(db)) // youtube.COST["videos.insert"]
    return {"approved": approved, "skipped": skipped, "uploads_left_today": left,
            "note": (f"{len(approved)} video(s) queued over {len(chans)} channel(s). Only {left} more upload(s) fit in today's "
                     "YouTube quota; the rest are scheduled for later and retried automatically.") if approved else
                    "Nothing was waiting for approval."}


class ScriptEdit(BaseModel):
    hook: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=2000)
    payoff: str = Field(min_length=1, max_length=500)
    alt_hook: str | None = None


@router.put("/scripts/{script_id}")
def edit_script(script_id: int, body: ScriptEdit, db: DB):
    """Human edit: stores a new version (old versions are kept for traceability)."""
    old = db.get(Script, script_id)
    if old is None:
        raise HTTPException(404, "Script not found")
    vo = " ".join(p.strip() for p in (body.hook, body.body, body.payoff))
    words = len(vo.split())
    latest = db.scalar(select(Script.version).where(Script.video_idea_id == old.video_idea_id)
                       .order_by(Script.version.desc()).limit(1))
    db.query(Script).filter(Script.video_idea_id == old.video_idea_id).update({"is_current": False})
    new = Script(video_idea_id=old.video_idea_id, version=(latest or 0) + 1, hook=body.hook,
                 alt_hook=body.alt_hook if body.alt_hook is not None else old.alt_hook, body=body.body,
                 payoff=body.payoff, voiceover_text=vo, scene_breakdown=old.scene_breakdown,
                 word_count=words, est_duration_s=round(words / WORDS_PER_SECOND, 1),
                 is_current=True, edited_by_human=True)
    db.add(new)
    db.flush()
    audit.record(db, ACTOR, "script.edited", "script", new.id, previous_version=old.version)
    db.commit()
    return row(new)


# -------------------------------- Calendar --------------------------------- #
@router.get("/calendar")
def calendar(db: DB, days: int = 14):
    now = engine.utcnow()
    start, end = now - timedelta(days=days), now + timedelta(days=days)

    def when(v: Video) -> datetime:
        return v.scheduled_for or v.created_at

    vids = db.scalars(select(Video).where(or_(Video.scheduled_for.between(start, end),
                                              Video.created_at.between(start, end)))).all()
    pubs = {p.video_id: p for p in db.scalars(select(PublishingRecord).where(
        PublishingRecord.video_id.in_([v.id for v in vids]), PublishingRecord.platform == "youtube"))} if vids else {}
    upcoming = db.scalars(select(PipelineRun).where(PipelineRun.status.in_(
        ("queued", "running", "blocked", "awaiting_approval"))).order_by(PipelineRun.id.desc()).limit(50)).all()
    return {
        "items": [{"video_id": v.id, "title": v.chosen_title or v.idea.title, "status": v.status,
                   "date": (pubs[v.id].published_at if v.id in pubs and pubs[v.id].published_at else when(v)).isoformat(),
                   "url": pubs[v.id].url if v.id in pubs else None} for v in vids],
        "tasks": [{"run_id": r.id, "kind": r.kind, "status": r.status, "stage": r.current_stage,
                   "created_at": r.created_at.isoformat()} for r in upcoming],
    }


@router.get("/scenes/{scene_id}")
def scene(scene_id: int, db: DB):
    s = db.get(AnimationScene, scene_id)
    if s is None:
        raise HTTPException(404, "Scene not found")
    return row(s)


class SceneEdit(BaseModel):
    template: str | None = None
    emphasis: str | None = Field(default=None, max_length=60)
    number: str | None = Field(default=None, max_length=14)
    icon: str | None = None
    camera: str | None = None
    transition: str | None = None


@router.patch("/scenes/{scene_id}")
def edit_scene(scene_id: int, body: SceneEdit, db: DB):
    """Change a scene's direction. Re-render the video afterwards to apply it."""
    s = db.get(AnimationScene, scene_id)
    if s is None:
        raise HTTPException(404, "Scene not found")
    changes = body.model_dump(exclude_none=True)
    for key, allowed in (("template", TEMPLATES), ("icon", ICONS), ("camera", CAMERAS), ("transition", TRANSITIONS)):
        if key in changes and changes[key] not in allowed:
            raise HTTPException(422, f"{key} must be one of: {', '.join(allowed)}")
    said = numbers(s.narration_segment)
    for key in ("emphasis", "number"):
        if key in changes and not numbers(changes[key]) <= said:
            raise HTTPException(422, f"On-screen {key} can only use numbers the narration says ({', '.join(sorted(said)) or 'none'})")
    d = {**s.direction, **changes}
    if d.get("template") == "big_number" and not numbers(d.get("number", "")):
        raise HTTPException(422, "big_number needs a number from the narration")
    s.direction, s.render_status = d, "pending"
    audit.record(db, ACTOR, "scene.edited", "animation_scene", s.id, **changes)
    db.commit()
    return row(s)


@router.post("/videos/{video_id}/rerender")
def rerender_video(video_id: int, db: DB):
    """Render again from the current storyboard; unchanged scenes come from the cache."""
    v = db.get(Video, video_id)
    if v is None:
        raise HTTPException(404, "Video not found")
    if not (v.storyboard_id and v.voiceover_id):
        raise HTTPException(409, "This video has no storyboard and narration yet")
    busy = db.scalar(select(PipelineRun).where(PipelineRun.video_id == v.id,
                                               PipelineRun.status.in_(("queued", "running"))))
    if busy:
        raise HTTPException(409, f"Run {busy.id} is already working on this video")
    for old in db.scalars(select(PipelineRun).where(PipelineRun.video_id == v.id,
                                                    PipelineRun.status.in_(("awaiting_approval", "blocked")))):
        engine.cancel_run(db, old.id, ACTOR)  # the re-render replaces it
    r = engine.create_run(db, "production", "manual", v.video_idea_id, actor=ACTOR,
                          start_at="video_production", video_id=v.id)
    db.commit()
    return run_json(r)


class RemakeBody(BaseModel):
    video_ids: list[int] = Field(min_length=1, max_length=10)


@router.post("/videos/remake", status_code=201)
def remake_videos(body: RemakeBody, db: DB):
    """Queue new 3D remakes of existing videos (same script and narration); originals are untouched."""
    from app import remake
    out = []
    for vid in body.video_ids:
        try:
            r = remake.remake_video(db, vid, ACTOR)
            out.append({"video_id": vid, "run_id": r.id, "new_video_id": r.video_id})
        except remake.RemakeError as e:
            out.append({"video_id": vid, "error": str(e)})
    db.commit()
    return out


def _media_file(path: str | None) -> Path:
    root = Path(get_settings().media_root).resolve()
    f = Path(path).resolve() if path else None
    if f is None or not f.is_file() or root not in f.parents:
        raise HTTPException(404, "File not found")
    return f


@router.get("/videos/{video_id}/file")
def video_file(video_id: int, db: DB):
    v = db.get(Video, video_id)
    return FileResponse(_media_file(v.file_path if v else None), media_type="video/mp4")


@router.get("/videos/{video_id}/cover")
def video_cover(video_id: int, db: DB):
    v = db.get(Video, video_id)
    return FileResponse(_media_file(v.thumbnail_path if v else None), media_type="image/jpeg")


class MetadataEdit(BaseModel):
    chosen_title: str = Field(min_length=1, max_length=100)
    description: str = Field(max_length=5000)
    hashtags: list[str] = Field(default_factory=list, max_length=15)
    keywords: list[str] = Field(default_factory=list, max_length=30)


@router.put("/videos/{video_id}/metadata")
def edit_metadata(video_id: int, body: MetadataEdit, db: DB):
    """Human edit of title/description before approval. Titles still pass the clickbait checks."""
    from app.agents.seo import clean_hashtag, clean_tag, title_problems
    v = db.get(Video, video_id)
    if v is None:
        raise HTTPException(404, "Video not found")
    if v.status in ("scheduled", "published", "uploaded"):
        raise HTTPException(409, "Already uploaded: edit it in YouTube Studio")
    script = db.get(Script, v.script_id) if v.script_id else None
    probs = title_problems(body.chosen_title.strip(), numbers(script.voiceover_text) if script else set())
    if probs:
        raise HTTPException(422, "Title: " + "; ".join(probs))
    v.chosen_title = body.chosen_title.strip()
    if v.chosen_title not in (v.titles or []):
        v.titles = [v.chosen_title, *(v.titles or [])][:4]
    v.description = body.description
    v.hashtags = [h for h in (clean_hashtag(x) for x in body.hashtags) if h]
    v.keywords = [k for k in (clean_tag(x) for x in body.keywords) if k]
    audit.record(db, ACTOR, "video.metadata_edited", "video", v.id)
    db.commit()
    return row(v)


class PromotionEdit(BaseModel):
    caption: str | None = Field(default=None, min_length=1, max_length=2200)
    status: str | None = Field(default=None, pattern="^(draft|approved|posted|skipped)$")


@router.patch("/promotions/{promo_id}")
def edit_promotion(promo_id: int, body: PromotionEdit, db: DB):
    """You post promotions yourself; this records edits and what you posted."""
    p = db.get(SocialPromotion, promo_id)
    if p is None:
        raise HTTPException(404, "Promotion not found")
    if body.caption is not None:
        p.caption = body.caption
    if body.status is not None:
        p.status = body.status
    audit.record(db, ACTOR, "promotion.updated", "social_promotion", p.id, status=p.status)
    db.commit()
    return row(p)


@router.get("/promotions/{promo_id}/asset")
def promotion_asset(promo_id: int, db: DB):
    p = db.get(SocialPromotion, promo_id)
    return FileResponse(_media_file(p.asset_path if p else None), media_type="video/mp4",
                        filename=f"promo_{promo_id}.mp4")
