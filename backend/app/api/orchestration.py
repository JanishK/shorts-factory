from datetime import timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app import audit
from app.api.deps import ACTOR, DB
from app.api.serializers import execution, row, run as run_json
from app.config import get_settings
from app.media import render3d
from app.integrations import INTEGRATIONS, resolve, status as integ_status
from app.models import Agent, AgentExecution, PipelineRun, Video, VideoIdea, WorkerHeartbeat
from app.orchestrator import engine
from app.orchestrator.pipelines import PIPELINES
from app.orchestrator.registry import REGISTRY

router = APIRouter(tags=["orchestration"])


@router.get("/agents")
def list_agents(db: DB):
    cfg = get_settings()
    now = engine.utcnow()
    workers_alive = db.scalar(select(func.count()).select_from(WorkerHeartbeat).where(
        WorkerHeartbeat.last_seen >= now - timedelta(seconds=cfg.worker_heartbeat_timeout_seconds))) or 0
    by_key = {i.key: i for i in INTEGRATIONS}
    out = []
    for a in db.scalars(select(Agent).order_by(Agent.id)):
        handler = REGISTRY.get(a.key)
        if handler is None:
            continue
        stats = db.execute(
            select(
                func.count().filter(AgentExecution.status.in_(("succeeded", "failed"))),
                func.count().filter(AgentExecution.status == "succeeded"),
                func.count().filter(AgentExecution.status == "failed"),
                func.avg(AgentExecution.duration_ms).filter(AgentExecution.status == "succeeded"),
                func.max(AgentExecution.finished_at).filter(AgentExecution.status.in_(("succeeded", "failed"))),
            ).where(AgentExecution.agent_id == a.id)
        ).one()
        finished, ok, failed, avg_ms, last = stats
        current = db.scalar(select(AgentExecution).where(AgentExecution.agent_id == a.id,
                                                          AgentExecution.status == "running").limit(1))
        last_error = db.scalar(select(AgentExecution.error).where(AgentExecution.agent_id == a.id,
                               AgentExecution.error.is_not(None)).order_by(AgentExecution.id.desc()).limit(1))
        needed = [by_key[resolve(k, cfg)] for k in handler.requires]
        missing = [i.name for i in needed if integ_status(i, cfg)["status"] != "ready"]
        if not a.enabled:
            state, reason = "offline", "Disabled"
        elif not handler.implemented:
            state, reason = "offline", f"Not built yet (Phase {handler.phase})"
        elif missing:
            state, reason = "offline", "Needs: " + ", ".join(missing)
        elif not workers_alive:
            state, reason = "offline", "No worker running"
        else:
            state, reason = "online", "Ready"
        out.append({
            **row(a), "is_agent": handler.is_agent, "implemented": handler.implemented,
            "requires": [resolve(k, cfg) for k in handler.requires], "uses_paid_api": handler.is_paid(cfg.llm_provider),
            "state": state, "state_reason": reason,
            "current_task": f"Run #{current.pipeline_run_id}" if current else None,
            "last_execution": last.isoformat() if last else None,
            "executions_finished": finished, "success_rate": (ok / finished) if finished else None,
            "failures": failed, "avg_duration_ms": float(avg_ms) if avg_ms is not None else None,
            "last_error": last_error,
        })
    return out


@router.get("/render3d/progress")
def render3d_progress():
    """Live progress of the 3D renders that are queued or running (frames done out of total, with an ETA)."""
    return render3d.progress(get_settings().media_root)


class AgentPatch(BaseModel):
    enabled: bool


def _activity_item(ex: AgentExecution, idea_titles: dict[int, str]) -> dict:
    run = ex.run
    title = idea_titles.get(run.video_idea_id) if run.video_idea_id else None
    title = title or f"{run.kind.capitalize()} run #{run.id}"
    link = f"/studio?video={run.video_id}" if run.video_id else f"/runs/{run.id}"
    return {
        "id": ex.id, "run_id": run.id, "title": title, "stage": ex.stage, "status": ex.status,
        "run_status": run.status, "error": ex.error, "link": link, "run_link": f"/runs/{run.id}",
        "at": (ex.finished_at or ex.started_at or ex.created_at).isoformat(),
    }


@router.get("/agents/{key}/activity")
def agent_activity(key: str, db: DB, limit: int = 8):
    """What one agent has done, has queued, is working on, and what needs the owner's review."""
    a = db.scalar(select(Agent).where(Agent.key == key))
    if a is None:
        raise HTTPException(404, "Unknown agent")
    limit = max(1, min(limit, 30))

    def fetch(*conds, order, n=limit):
        q = (select(AgentExecution).options(selectinload(AgentExecution.run))
             .where(AgentExecution.agent_id == a.id, *conds).order_by(order).limit(n))
        return list(db.scalars(q))

    live = ~PipelineRun.status.in_(("cancelled", "succeeded"))
    done = fetch(AgentExecution.status == "succeeded", order=AgentExecution.finished_at.desc())
    working = fetch(AgentExecution.status.in_(("running", "retrying")), order=AgentExecution.id.desc())
    queued = fetch(AgentExecution.status.in_(("pending", "waiting")),
                   AgentExecution.pipeline_run_id.in_(select(PipelineRun.id).where(PipelineRun.status.in_(("queued", "running")))),
                   order=AgentExecution.id.asc())
    review = fetch(AgentExecution.status.in_(("failed", "not_connected")),
                   AgentExecution.pipeline_run_id.in_(select(PipelineRun.id).where(live)),
                   order=AgentExecution.id.desc())
    seen = {e.id for e in review}
    review += [e for e in fetch(AgentExecution.status == "succeeded",
                                AgentExecution.pipeline_run_id.in_(select(PipelineRun.id).where(PipelineRun.status == "awaiting_approval")),
                                order=AgentExecution.id.desc()) if e.id not in seen]
    # Videos waiting for a human decision belong to the agents that hand them over.
    video_review = []
    if key in ("quality_control", "publisher"):
        for v in db.scalars(select(Video).where(Video.status == "awaiting_approval").order_by(Video.id.desc()).limit(limit)):
            video_review.append({"id": -v.id, "run_id": None, "title": v.chosen_title or f"Video #{v.id}", "stage": "approval",
                                 "status": "awaiting_approval", "run_status": "awaiting_approval", "error": None,
                                 "link": f"/studio?video={v.id}", "run_link": None, "at": v.created_at.isoformat()})
    ids = {e.run.video_idea_id for e in done + working + queued + review if e.run.video_idea_id}
    titles = {i.id: i.title for i in db.scalars(select(VideoIdea).where(VideoIdea.id.in_(ids)))} if ids else {}
    out = lambda xs: [_activity_item(e, titles) for e in xs]
    return {"agent": a.key, "done": out(done), "working": out(working), "queued": out(queued),
            "review": video_review + out(review)}


@router.patch("/agents/{key}")
def patch_agent(key: str, body: AgentPatch, db: DB):
    a = db.scalar(select(Agent).where(Agent.key == key))
    if a is None:
        raise HTTPException(404, "Agent not found")
    a.enabled = body.enabled
    audit.record(db, ACTOR, "agent.enabled" if body.enabled else "agent.disabled", "agent", a.id)
    db.commit()
    return row(a)


@router.get("/pipelines")
def pipeline_definitions():
    return {k: [{"stage": s, "name": REGISTRY[s].name} for s in v] for k, v in PIPELINES.items()}


class RunCreate(BaseModel):
    kind: str
    video_idea_id: int | None = None


@router.post("/pipeline-runs", status_code=201)
def create_run(body: RunCreate, db: DB):
    if body.kind == "production":
        idea = db.get(VideoIdea, body.video_idea_id) if body.video_idea_id else None
        if idea is None or idea.status != "approved":
            raise HTTPException(422, "Production runs need an approved video idea.")
        idea.status = "in_production"
    try:
        r = engine.create_run(db, body.kind, "manual", body.video_idea_id, actor=ACTOR)
    except engine.PipelineError as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    db.refresh(r)
    return run_json(r)


@router.get("/pipeline-runs")
def list_runs(db: DB, limit: int = 50, kind: str | None = None, status: str | None = None):
    q = select(PipelineRun).options(selectinload(PipelineRun.executions).selectinload(AgentExecution.agent))
    if kind:
        q = q.where(PipelineRun.kind == kind)
    if status:
        q = q.where(PipelineRun.status == status)
    runs = db.scalars(q.order_by(PipelineRun.id.desc()).limit(min(limit, 200))).all()
    return [run_json(r) for r in runs]


@router.get("/pipeline-runs/{run_id}")
def get_run(run_id: int, db: DB):
    r = db.get(PipelineRun, run_id)
    if r is None:
        raise HTTPException(404, "Run not found")
    return run_json(r, with_logs=True)


@router.post("/pipeline-runs/{run_id}/cancel")
def cancel(run_id: int, db: DB):
    try:
        r = engine.cancel_run(db, run_id, ACTOR)
    except engine.PipelineError as e:
        raise HTTPException(409, str(e)) from e
    db.commit()
    return run_json(r)


@router.post("/pipeline-runs/{run_id}/approve-publish")
def approve_publish(run_id: int, db: DB):
    try:
        r = engine.approve_publishing(db, run_id, ACTOR)
    except engine.PipelineError as e:
        raise HTTPException(409, str(e)) from e
    db.commit()
    return run_json(r)


@router.post("/executions/{execution_id}/retry")
def retry(execution_id: int, db: DB):
    try:
        ex = engine.retry_stage(db, execution_id, ACTOR)
    except engine.PipelineError as e:
        raise HTTPException(409, str(e)) from e
    db.commit()
    return execution(ex)


@router.get("/executions/{execution_id}")
def get_execution(execution_id: int, db: DB):
    ex = db.get(AgentExecution, execution_id)
    if ex is None:
        raise HTTPException(404, "Execution not found")
    return execution(ex, with_logs=True)
