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
from app.models import Agent, AgentExecution, PipelineRun, VideoIdea, WorkerHeartbeat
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
    """Live progress of the Blender 3D renders that are queued or running (frames done out of total, with an ETA)."""
    return render3d.progress(get_settings().media_root)


class AgentPatch(BaseModel):
    enabled: bool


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
