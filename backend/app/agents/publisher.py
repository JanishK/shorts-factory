"""YouTube Publisher (a pipeline stage, not one of the 12 agents).

Runs only after a human approved the video (or auto-publish is on). Uploads
through the official API with the operator's OAuth connection, at the next
free publish slot when scheduling is on. An unaudited Google Cloud project
can only upload private videos: YouTube enforces that, not this code.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app import youtube
from app.agents._common import current_video
from app.models import PublishingRecord, Video
from app.orchestrator.base import BaseAgent, PermanentError, StageContext, StageResult

MIN_LEAD = timedelta(minutes=20)
SLOT_GAP = timedelta(minutes=30)


def next_slot(db, settings: dict, now: datetime | None = None) -> datetime | None:
    """First publish slot at least 20 minutes away that no other video holds."""
    slots = sorted(settings["publishing_times"])
    if not slots:
        return None
    tz = ZoneInfo(settings["publishing_timezone"])
    now = (now or datetime.now(UTC)).astimezone(tz)
    taken = [t for t in db.scalars(select(Video.scheduled_for).where(Video.scheduled_for.is_not(None))) if t]
    for day in range(30):
        d = (now + timedelta(days=day)).date()
        for hhmm in slots:
            h, m = map(int, hhmm.split(":"))
            cand = datetime(d.year, d.month, d.day, h, m, tzinfo=tz)
            if cand < now + MIN_LEAD or any(abs(cand - t) < SLOT_GAP for t in taken):
                continue
            return cand.astimezone(UTC)
    return None


class Publisher(BaseAgent):
    key, name, phase = "publishing", "YouTube Publisher", 4
    description = "Uploads approved videos through the official YouTube Data API with OAuth, at the next free publish slot, within quota."
    is_agent, implemented = False, True
    requires = ("youtube_oauth",)

    def run(self, ctx: StageContext) -> StageResult:
        db = ctx.db
        video = current_video(ctx)
        done = db.scalar(select(PublishingRecord).where(PublishingRecord.video_id == video.id,
                                                        PublishingRecord.status == "uploaded"))
        if done:
            ctx.log("info", f"already uploaded as {done.external_id}; not uploading twice")
            return StageResult(output={"youtube_id": done.external_id, "url": done.url})
        if video.status == "rejected":
            raise PermanentError("The video was rejected")
        if not video.file_path or (video.qc_score or 0) < ctx.settings["min_quality_score"]:
            raise PermanentError("Only rendered videos that passed QC can be published")
        if not video.chosen_title:
            raise PermanentError("The video has no title: the SEO stage writes it")

        publish_at = next_slot(db, ctx.settings) if ctx.settings["schedule_uploads"] else None
        privacy = ctx.settings["upload_visibility"]
        tags = [*video.keywords, *[h.lstrip("#") for h in video.hashtags if h.lower() != "#shorts"]]
        vid = youtube.upload(db, video.file_path, title=video.chosen_title, description=video.description or "",
                             tags=list(dict.fromkeys(tags))[:15], privacy=privacy, publish_at=publish_at,
                             synthetic=video.synthetic_disclosure)
        ch = youtube.connected_channel(db)
        url = f"https://www.youtube.com/shorts/{vid}"
        db.add(PublishingRecord(video_id=video.id, channel_id=ch.id if ch else None, status="uploaded", external_id=vid,
                                url=url, visibility="private" if publish_at else privacy, scheduled_for=publish_at,
                                published_at=None if publish_at else datetime.now(UTC)))
        video.scheduled_for = publish_at
        from app.agents.marketing import schedule_promotions
        schedule_promotions(db, video, publish_at or datetime.now(UTC), url)
        video.status = "scheduled" if publish_at else ("published" if privacy == "public" else "uploaded")
        when = f"scheduled for {publish_at:%Y-%m-%d %H:%M} UTC" if publish_at else privacy
        ctx.log("info", f"uploaded {vid} ({when}); quota used today {youtube.quota_used_today(db)}/{youtube.DAILY_QUOTA}")
        return StageResult(output={"youtube_id": vid, "url": url, "scheduled_for": publish_at.isoformat() if publish_at else None})
