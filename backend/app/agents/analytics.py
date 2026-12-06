"""Agent 11: Analytics.

Reads private YouTube Analytics for each uploaded video with the
operator's OAuth connection. Data arrives 2-3 days late, so milestones are
captured once their days are final:

  24h - the publish day, captured from day 3
  48h - the first two days, captured from day 4
  7d  - the first seven days, plus retention curve and traffic sources, from day 9
  daily rows - one per day for the first 28 days (charts over time)

Missing numbers stay empty; nothing is estimated.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app import youtube
from app.models import PublishingRecord, VideoAnalytics
from app.orchestrator.base import BaseAgent, StageContext, StageResult

LAG_DAYS = 2
MILESTONES = {"24h": 1, "48h": 2, "7d": 7}
DAILY_WINDOW = 28
METRICS = "views,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained"


def _apply(row: VideoAnalytics, m: dict) -> None:
    row.views = int(m.get("views", 0) or 0)
    row.avg_view_duration_s = float(m["averageViewDuration"]) if m.get("averageViewDuration") is not None else None
    row.avg_pct_viewed = float(m["averageViewPercentage"]) if m.get("averageViewPercentage") is not None else None
    row.likes, row.comments = int(m.get("likes", 0) or 0), int(m.get("comments", 0) or 0)
    row.shares, row.subscribers_gained = int(m.get("shares", 0) or 0), int(m.get("subscribersGained", 0) or 0)


class AnalyticsAgent(BaseAgent):
    key, name, phase = "analytics", "Analytics", 6
    description = "Pulls private YouTube Analytics at 24h, 48h and 7d plus daily rows, retention curves and traffic sources, once the data is final."
    requires, implemented = ("youtube_analytics",), True

    def run(self, ctx: StageContext) -> StageResult:
        db = ctx.db
        today = datetime.now(UTC).date()
        final_through = today - timedelta(days=LAG_DAYS + 1)
        recs = db.scalars(select(PublishingRecord).where(PublishingRecord.status == "uploaded", PublishingRecord.platform == "youtube",
                                                         PublishingRecord.external_id.is_not(None))).all()
        captured, calls = [], 0
        for rec in recs:
            live = (rec.scheduled_for or rec.published_at or rec.created_at)
            start: date = live.astimezone(UTC).date()
            if start > final_through:
                continue
            have = {(a.snapshot, a.day) for a in db.scalars(select(VideoAnalytics).where(VideoAnalytics.video_id == rec.video_id))}
            chan = youtube.connected_channel(db, rec.channel_id) if rec.channel_id else None
            if rec.channel_id and chan is None:
                continue  # that channel was disconnected: nothing to read it with
            filt = f"video=={rec.external_id}"
            for snap, days in MILESTONES.items():
                end = start + timedelta(days=days - 1)
                if end > final_through or (snap, end) in have:
                    continue
                rows = youtube.analytics_report(db, chan, startDate=start.isoformat(), endDate=end.isoformat(), metrics=METRICS,
                                                filters=filt)
                calls += 1
                row = VideoAnalytics(video_id=rec.video_id, publishing_record_id=rec.id, snapshot=snap, day=end)
                _apply(row, rows[0] if rows else {})
                if snap == "7d":
                    curve = youtube.analytics_report(db, chan, startDate=start.isoformat(), endDate=end.isoformat(),
                                                     metrics="audienceWatchRatio", dimensions="elapsedVideoTimeRatio", filters=filt)
                    sources = youtube.analytics_report(db, chan, startDate=start.isoformat(), endDate=end.isoformat(),
                                                       metrics="views", dimensions="insightTrafficSourceType", filters=filt)
                    calls += 2
                    row.retention_curve = [[float(r["elapsedVideoTimeRatio"]), float(r["audienceWatchRatio"])] for r in curve]
                    row.traffic_sources = {r["insightTrafficSourceType"]: int(r["views"]) for r in sources}
                db.add(row)
                captured.append(f"{rec.external_id}:{snap}")
            # Daily rows for the first 28 days, fetched in one query per video.
            last_daily = max((d for s, d in have if s == "daily" and d), default=start - timedelta(days=1))
            d_from, d_to = last_daily + timedelta(days=1), min(final_through, start + timedelta(days=DAILY_WINDOW - 1))
            if d_from <= d_to:
                rows = youtube.analytics_report(db, chan, startDate=d_from.isoformat(), endDate=d_to.isoformat(), metrics=METRICS,
                                                dimensions="day", filters=filt, sort="day")
                calls += 1
                for r in rows:
                    row = VideoAnalytics(video_id=rec.video_id, publishing_record_id=rec.id, snapshot="daily",
                                         day=date.fromisoformat(r["day"]))
                    _apply(row, r)
                    db.add(row)
        db.flush()
        ctx.log("info", f"{len(captured)} milestone snapshot(s) from {len(recs)} uploaded video(s), {calls} API call(s)")
        return StageResult(output={"captured": captured, "api_calls": calls, "videos": len(recs)})
