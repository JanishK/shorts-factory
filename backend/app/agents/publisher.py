"""YouTube Publisher (a pipeline stage, not one of the 12 agents).

Runs only after a human approved the video (or auto-publish is on). Uploads
through the official API with the operator's OAuth connection, at the next
free publish slot when scheduling is on. An unaudited Google Cloud project
can only upload private videos: YouTube enforces that, not this code.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app import youtube
from app.agents._common import current_video
from app.models import Channel, PublishingRecord, Video
from app.orchestrator.base import BaseAgent, PermanentError, StageContext, StageResult

MIN_LEAD = timedelta(minutes=20)
SLOT_GAP = timedelta(minutes=30)


def next_slot(db, settings: dict, now: datetime | None = None, channel: Channel | None = None) -> datetime | None:
    """First publish slot at least 20 minutes away that no other video of this channel holds.

    A channel may have its own slots and a daily cap; slots are per channel because two channels
    posting at the same minute is fine, two videos on one channel are not.
    """
    slots = sorted((channel.publish_times if channel and channel.publish_times else None) or settings["publishing_times"])
    if not slots:
        return None
    cap = channel.daily_upload_cap if channel else None
    tz = ZoneInfo(settings["publishing_timezone"])
    now = (now or datetime.now(UTC)).astimezone(tz)
    q = select(Video.scheduled_for).where(Video.scheduled_for.is_not(None))
    if channel is not None:
        q = q.where(Video.channel_id == channel.id)
    taken = [t for t in db.scalars(q) if t]
    per_day: dict = {}
    for t in taken:
        per_day[t.astimezone(tz).date()] = per_day.get(t.astimezone(tz).date(), 0) + 1
    for day in range(30):
        d = (now + timedelta(days=day)).date()
        for hhmm in slots:
            h, m = map(int, hhmm.split(":"))
            cand = datetime(d.year, d.month, d.day, h, m, tzinfo=tz)
            if cand < now + MIN_LEAD or any(abs(cand - t) < SLOT_GAP for t in taken):
                continue
            if cap is not None and per_day.get(d, 0) >= cap:
                continue
            return cand.astimezone(UTC)
    return None


def pick_channel(db, video: Video, settings: dict) -> Channel:
    """The channel this video goes to: the one it was assigned, else the connected channel whose queue
    will publish it soonest (ties go to the one with fewer videos waiting)."""
    chans = youtube.connected_channels(db, only_enabled=True)
    if video.channel_id:
        ch = next((c for c in chans if c.id == video.channel_id), None)
        if ch is None:
            raise PermanentError("The channel this video is assigned to is not connected or is paused")
        return ch
    if not chans:
        raise PermanentError("YouTube is not connected. Connect it in Settings.")
    far = datetime.max.replace(tzinfo=UTC)

    def key(c: Channel):
        waiting = db.scalar(select(func.count()).select_from(Video).where(
            Video.channel_id == c.id, Video.scheduled_for > datetime.now(UTC))) or 0
        slot = next_slot(db, settings, channel=c) if settings["schedule_uploads"] else None
        return (slot or far, waiting, c.id)
    return min(chans, key=key)


class Publisher(BaseAgent):
    key, name, phase = "publishing", "YouTube Publisher", 4
    description = "Uploads approved videos through the official YouTube Data API with OAuth, at the next free publish slot, within quota."
    is_agent, implemented = False, True
    requires = ("youtube_oauth",)

    def run(self, ctx: StageContext) -> StageResult:
        db = ctx.db
        video = current_video(ctx)
        done = db.scalar(select(PublishingRecord).where(PublishingRecord.video_id == video.id,
                                                        PublishingRecord.platform == "youtube",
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

        ch = pick_channel(db, video, ctx.settings)
        video.channel_id = ch.id  # holds the slot below and keeps a retry on the same channel
        publish_at = next_slot(db, ctx.settings, channel=ch) if ctx.settings["schedule_uploads"] else None
        privacy = ctx.settings["upload_visibility"]
        tags = [*video.keywords, *[h.lstrip("#") for h in video.hashtags if h.lower() != "#shorts"]]
        vid = youtube.upload(db, video.file_path, title=video.chosen_title, description=video.description or "",
                             tags=list(dict.fromkeys(tags))[:15], privacy=privacy, publish_at=publish_at,
                             synthetic=video.synthetic_disclosure, channel=ch)
        url = f"https://www.youtube.com/shorts/{vid}"
        db.add(PublishingRecord(video_id=video.id, channel_id=ch.id, status="uploaded", external_id=vid,
                                url=url, visibility="private" if publish_at else privacy, scheduled_for=publish_at,
                                published_at=None if publish_at else datetime.now(UTC)))
        video.scheduled_for = publish_at
        from app.agents.marketing import schedule_promotions
        schedule_promotions(db, video, publish_at or datetime.now(UTC), url)
        try:  # TikTok follows YouTube's slot; it can never fail the YouTube upload
            from app import tiktok
            tiktok.queue(db, video, publish_at)
        except Exception as e:  # noqa: BLE001
            ctx.log("warning", f"could not queue the TikTok post: {e}")
        video.status = "scheduled" if publish_at else ("published" if privacy == "public" else "uploaded")
        when = f"scheduled for {publish_at:%Y-%m-%d %H:%M} UTC" if publish_at else privacy
        ctx.log("info", f"uploaded {vid} to {ch.name} ({when}); quota used today {youtube.quota_used_today(db)}/{youtube.DAILY_QUOTA}")
        return StageResult(output={"youtube_id": vid, "url": url, "scheduled_for": publish_at.isoformat() if publish_at else None})
