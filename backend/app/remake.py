"""Remake published Shorts in the current 3D style.

A remake reuses the original's idea, script, narration and storyboard, makes a NEW video row and
runs it from the render stage on (3D render -> QC -> SEO -> marketing -> publishing), so it goes
through the normal gates and upload slots. The original upload is never touched. SEO avoids the
original's exact title. Remakes are queued one run per video; the render lane (cap 1) renders
them one at a time, and publishing hands out the usual free slots.

CLI (on the Mac):  docker compose exec backend python -m app.remake "Wu-Tang" "Santa Muerte" --dry-run
"""
from __future__ import annotations

import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.models import PipelineRun, PublishingRecord, Video
from app.orchestrator import engine


class RemakeError(Exception):
    pass


def remake_video(db: Session, video_id: int, actor: str = "remake") -> PipelineRun:
    old = db.get(Video, video_id)
    if old is None:
        raise RemakeError(f"Video {video_id} not found")
    if not (old.script_id and old.storyboard_id and old.voiceover_id):
        raise RemakeError(f"Video {video_id} has no script, storyboard and narration to reuse")
    pending = db.scalar(select(Video.id).join(PipelineRun, PipelineRun.video_id == Video.id).where(
        PipelineRun.status.in_(("queued", "running", "awaiting_approval", "blocked")),
        PipelineRun.context["remake_of"].astext == str(old.id)))
    if pending:
        raise RemakeError(f"Video {video_id} already has a remake in progress (video {pending})")
    new = Video(video_idea_id=old.video_idea_id, script_id=old.script_id, storyboard_id=old.storyboard_id,
                voiceover_id=old.voiceover_id, status="draft", duration_s=old.duration_s,
                animation_style=old.animation_style, voice_personality=old.voice_personality,
                titles=list(old.titles or []), chosen_title=old.chosen_title, description=old.description,
                hashtags=list(old.hashtags or []), keywords=list(old.keywords or []),
                synthetic_disclosure=old.synthetic_disclosure, channel_id=old.channel_id)
    db.add(new)
    db.flush()
    run = engine.create_run(db, "production", "remake", old.video_idea_id, context={"remake_of": old.id},
                            actor=actor, start_at="video_production", video_id=new.id)
    audit.record(db, actor, "video.remake_queued", "video", new.id, original=old.id)
    return run


def find_videos(db: Session, needle: str) -> list[Video]:
    """Published videos whose title contains `needle` (case-insensitive), newest first."""
    q = select(Video).join(PublishingRecord, PublishingRecord.video_id == Video.id).where(
        PublishingRecord.status == "uploaded", Video.chosen_title.ilike(f"%{needle}%")).order_by(Video.id.desc())
    seen, out = set(), []
    for v in db.scalars(q):
        if v.id not in seen:
            seen.add(v.id)
            out.append(v)
    return out


def main(argv: list[str]) -> int:
    from app.db import SessionLocal
    dry = "--dry-run" in argv
    ids = [a for a in argv if a.isdigit()]
    needles = [a for a in argv if not a.startswith("--") and not a.isdigit()]
    with SessionLocal() as db:
        vids: list[Video] = [v for i in ids if (v := db.get(Video, int(i)))]
        for n in needles:
            found = find_videos(db, n)
            if not found:
                print(f"NO MATCH: {n}")
                continue
            if len(found) > 1:
                print(f"{n!r} matches {len(found)} videos, using the newest; others: {[f.id for f in found[1:]]}")
            vids.append(found[0])
        for v in vids:
            print(f"video {v.id}: {v.chosen_title}")
            if dry:
                continue
            try:
                r = remake_video(db, v.id)
                db.commit()
                print(f"  -> remake queued as run {r.id}, new video {r.video_id}")
            except RemakeError as e:
                db.rollback()
                print(f"  -> skipped: {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
