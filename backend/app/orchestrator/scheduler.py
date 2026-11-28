"""Autopilot: starts pipelines on a schedule when enabled in Settings.

Off by default. It never stacks runs: a new discovery run is created only when
no discovery run is queued, running or blocked, and production runs are capped
by the daily video target.
"""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import settings_service
from app.models import PipelineRun, VideoIdea
from app.orchestrator.engine import create_run, utcnow

ACTIVE = ("queued", "running", "blocked", "awaiting_approval")


def tick(db: Session) -> list[int]:
    s = settings_service.get_all(db)
    if not s["autopilot_enabled"]:
        return []
    created: list[int] = []
    now = utcnow()

    # Discovery every N hours
    active_discovery = db.scalar(select(func.count()).select_from(PipelineRun)
                                 .where(PipelineRun.kind == "discovery", PipelineRun.status.in_(ACTIVE)))
    last = db.scalar(select(func.max(PipelineRun.created_at)).where(PipelineRun.kind == "discovery"))
    if not active_discovery and (last is None or now - last >= timedelta(hours=s["trend_discovery_interval_hours"])):
        created.append(create_run(db, "discovery", trigger="schedule").id)

    # Production up to the daily target, from approved ideas, best score first
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    started_today = db.scalar(select(func.count()).select_from(PipelineRun)
                              .where(PipelineRun.kind == "production", PipelineRun.created_at >= day_start))
    remaining = s["daily_video_target"] - (started_today or 0)
    if remaining > 0:
        ideas = db.scalars(select(VideoIdea).where(VideoIdea.status == "approved")
                           .order_by(VideoIdea.score_total.desc().nullslast()).limit(remaining)).all()
        for idea in ideas:
            idea.status = "in_production"
            created.append(create_run(db, "production", trigger="schedule", video_idea_id=idea.id).id)

    db.commit()
    return created
