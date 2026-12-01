"""Pipeline engine: creates runs, hands stages to agents, records results.

Queueing uses PostgreSQL (`SELECT ... FOR UPDATE SKIP LOCKED`) so that several
workers can run safely without Redis. Every stage has its own status, attempt
counter, logs and error, and a failing stage never silently breaks the run:
the run moves to `failed` or `blocked` with the reason attached.

Execution statuses
  waiting          earlier stages not finished yet
  pending          ready to be claimed by a worker
  running          claimed by a worker
  retrying         failed transiently; will run again at next_attempt_at
  succeeded        done
  failed           exhausted retries or hit a permanent error
  not_implemented  agent logic not built in this release      (blocks run)
  not_connected    a required integration is not ready         (blocks run)
  disabled         agent switched off in the dashboard          (blocks run)
  budget_exceeded  paid-API spend cap reached                   (blocks run)
  cancelled        run was cancelled
"""
from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit, settings_service
from app.config import get_settings
from app.integrations import INTEGRATIONS, resolve, status as integration_status
from app.models import Agent, AgentExecution, ExecutionLog, PipelineRun, Video
from app.orchestrator.base import (
    BaseAgent,
    BudgetExceeded,
    NotImplementedYet,
    PermanentError,
    StageContext,
    StageResult,
    WaitForExternal,
)
from app.orchestrator.pipelines import APPROVAL_GATED_STAGES, LANES, MAX_REWORK_LOOPS, PIPELINES
from app.orchestrator.registry import REGISTRY

log = logging.getLogger(__name__)

BLOCKING_STATUSES = {"not_implemented", "not_connected", "disabled", "budget_exceeded"}
CLAIMABLE_STATUSES = ("pending", "retrying")
RETRY_BASE_SECONDS = 15
RETRY_MAX_SECONDS = 15 * 60


def utcnow() -> datetime:
    return datetime.now(UTC)


class PipelineError(ValueError):
    pass


# --------------------------------------------------------------------------- #
# Creating and controlling runs
# --------------------------------------------------------------------------- #
def create_run(db: Session, kind: str, trigger: str = "manual", video_idea_id: int | None = None,
               context: dict | None = None, actor: str = "system", start_at: str | None = None,
               video_id: int | None = None) -> PipelineRun:
    """`start_at` skips the stages before it (e.g. re-render an existing video
    from `video_production` after a scene edit); `video_id` attaches the run to
    that video."""
    if kind not in PIPELINES:
        raise PipelineError(f"Unknown pipeline kind: {kind}")
    if kind == "production" and video_idea_id is None:
        raise PipelineError("A production run needs an approved video idea.")

    max_attempts = settings_service.get(db, "max_stage_attempts")
    agent_ids = {a.key: a.id for a in db.scalars(select(Agent))}
    stages = PIPELINES[kind]
    if start_at is not None and start_at not in stages:
        raise PipelineError(f"{start_at} is not a stage of the {kind} pipeline")
    first = stages.index(start_at) if start_at else 0
    run = PipelineRun(kind=kind, trigger=trigger, video_idea_id=video_idea_id, video_id=video_id, status="queued",
                      context={"outputs": {}, **(context or {})})
    db.add(run)
    db.flush()
    # Starting directly at the approval gate never skips the human approval.
    gated = stages[first] in APPROVAL_GATED_STAGES and not settings_service.get(db, "auto_publish")
    for i, stage in enumerate(stages):
        status = "skipped" if i < first else ("pending" if i == first and not gated else "waiting")
        db.add(AgentExecution(
            pipeline_run_id=run.id, stage=stage, sequence=i, agent_id=agent_ids.get(stage),
            status=status, max_attempts=max_attempts, input={},
        ))
    run.current_stage = stages[first]
    if gated:
        run.status = "awaiting_approval"
        if video_id:
            db.query(Video).filter(Video.id == video_id).update({"status": "awaiting_approval"})
    audit.record(db, actor, "pipeline.created", "pipeline_run", run.id, kind=kind, trigger=trigger)
    db.flush()
    return run


AUTO_ACTOR = "auto-review"


def _decide(db: Session, run: PipelineRun, video: Video, approved: bool, note: str, actor: str) -> str:
    """Record a decision on a video waiting at the approval gate and move its run."""
    video.decision_note = note
    if approved:
        video.status, video.approved_at = "approved", utcnow()
        approve_publishing(db, run.id, actor)
    else:
        video.status = "rejected"
        cancel_run(db, run.id, actor)
        run.error = note
    audit.record(db, actor, f"video.{'approved' if approved else 'rejected'}", "video", video.id, note=note)
    return "approved" if approved else "rejected"


def auto_review_run(db: Session, run: PipelineRun, settings: dict) -> str | None:
    """Decide a run waiting at the approval gate from its video's QC score.

    At or above `min_quality_score` the video is approved and goes on to
    publishing; below it, it is rejected (archived, nothing is published). The
    reason is stored on the video. Returns the decision, or None when a human
    has to decide (no score recorded).
    """
    video = db.get(Video, run.video_id) if run.video_id else None
    if video is None or video.qc_score is None:
        return None
    score, threshold = video.qc_score, settings["min_quality_score"]
    if score >= threshold:
        return _decide(db, run, video, True, f"Auto-approved: QC score {score:g} is at or above the {threshold} threshold.",
                       AUTO_ACTOR)
    return _decide(db, run, video, False, f"Auto-rejected: QC score {score:g} is below the {threshold} threshold.",
                   AUTO_ACTOR)


def auto_review_waiting(db: Session) -> dict[str, int]:
    """Apply the QC-score rule to every video already waiting for approval. Commits."""
    settings = settings_service.get_all(db)
    if not settings["auto_review"]:
        return {}
    runs = db.scalars(select(PipelineRun).where(PipelineRun.status == "awaiting_approval",
                                                PipelineRun.video_id.is_not(None))
                      .with_for_update(skip_locked=True)).all()
    out = {"approved": 0, "rejected": 0, "left_for_you": 0}
    for run in runs:
        try:
            decision = auto_review_run(db, run, settings)
        except PipelineError:
            decision = None
        out[decision or "left_for_you"] += 1
    db.commit()
    return out


def _add_log(db: Session, ex: AgentExecution, level: str, message: str) -> None:
    db.add(ExecutionLog(execution_id=ex.id, level=level, message=message))
    getattr(log, "warning" if level == "warn" else level if level in ("info", "error") else "info")(
        "[run %s/%s] %s", ex.pipeline_run_id, ex.stage, message)


def retry_stage(db: Session, execution_id: int, actor: str) -> AgentExecution:
    ex = db.get(AgentExecution, execution_id)
    if ex is None:
        raise PipelineError("Execution not found")
    if ex.status not in BLOCKING_STATUSES | {"failed"}:
        raise PipelineError(f"Only failed or blocked stages can be retried (status is {ex.status}).")
    ex.status, ex.attempt, ex.error, ex.next_attempt_at = "pending", 0, None, None
    # The failure cancelled every later stage; put them back in line, or the run
    # reaches the approval gate with a cancelled publishing stage.
    for later in ex.run.executions:
        if later.sequence > ex.sequence and later.status == "cancelled":
            later.status = "waiting"
    ex.run.status, ex.run.error, ex.run.finished_at = "running", None, None
    ex.run.current_stage = ex.stage
    _add_log(db, ex, "info", f"Manual retry requested by {actor}")
    audit.record(db, actor, "pipeline.stage_retry", "agent_execution", ex.id, stage=ex.stage)
    return ex


def cancel_run(db: Session, run_id: int, actor: str) -> PipelineRun:
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise PipelineError("Run not found")
    if run.status in ("succeeded", "failed", "cancelled"):
        raise PipelineError(f"Run already {run.status}")
    for ex in run.executions:
        if ex.status in ("waiting", "pending", "retrying", *BLOCKING_STATUSES):
            ex.status = "cancelled"
    run.status, run.finished_at = "cancelled", utcnow()
    audit.record(db, actor, "pipeline.cancelled", "pipeline_run", run.id)
    return run


def approve_publishing(db: Session, run_id: int, actor: str) -> PipelineRun:
    run = db.get(PipelineRun, run_id)
    if run is None or run.status != "awaiting_approval":
        raise PipelineError("Run is not awaiting approval")
    gate = next((ex for ex in run.executions if ex.stage in APPROVAL_GATED_STAGES and ex.status == "waiting"), None)
    if gate is None:
        raise PipelineError("This run has no publishing stage waiting for approval")
    gate.status = "pending"
    run.status = "running"
    run.current_stage = gate.stage
    _add_log(db, gate, "info", f"Publishing approved by {actor}")
    audit.record(db, actor, "pipeline.publish_approved", "pipeline_run", run.id)
    return run


# --------------------------------------------------------------------------- #
# Worker side
# --------------------------------------------------------------------------- #
def lane_filter(lane: str):
    """SQL condition selecting the stages that belong to `lane`."""
    if lane == "light":
        heavy = [s for name, stages in LANES.items() if name != "light" for s in stages]
        return AgentExecution.stage.not_in(heavy)
    return AgentExecution.stage.in_(LANES[lane])


def claim_next(db: Session, worker_id: str, lane: str | None = None) -> AgentExecution | None:
    """Atomically claim one runnable stage (of one lane, if given). Commits the claim.

    Oldest run first, so videos already in flight finish before new ones start.
    """
    now = utcnow()
    stmt = (
        select(AgentExecution)
        .where(AgentExecution.status.in_(CLAIMABLE_STATUSES))
        .where((AgentExecution.next_attempt_at.is_(None)) | (AgentExecution.next_attempt_at <= now))
    )
    if lane is not None:
        stmt = stmt.where(lane_filter(lane))
    stmt = (
        stmt.order_by(AgentExecution.pipeline_run_id, AgentExecution.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    ex = db.scalars(stmt).first()
    if ex is None:
        db.rollback()
        return None
    ex.status = "running"
    ex.attempt += 1
    ex.locked_by = worker_id
    ex.started_at = now
    ex.run.status = "running"
    ex.run.current_stage = ex.stage
    ex.run.started_at = ex.run.started_at or now
    _add_log(db, ex, "info", f"Attempt {ex.attempt}/{ex.max_attempts} started on {worker_id}")
    db.commit()
    return ex


def spend_today(db: Session) -> Decimal:
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    total = db.scalar(select(func.coalesce(func.sum(AgentExecution.cost_usd), 0))
                      .where(AgentExecution.created_at >= start))
    return Decimal(total or 0)


def spend_this_month(db: Session) -> Decimal:
    start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    total = db.scalar(select(func.coalesce(func.sum(AgentExecution.cost_usd), 0))
                      .where(AgentExecution.created_at >= start))
    return Decimal(total or 0)


def _preflight(db: Session, ex: AgentExecution, handler: BaseAgent, settings: dict) -> tuple[str, str] | None:
    """Return (status, reason) if the stage cannot run, else None."""
    if ex.agent is not None and not ex.agent.enabled:
        return "disabled", f"{handler.name} is disabled in Agent Monitoring."
    if not handler.implemented:
        return "not_implemented", f"{handler.name} is planned for Phase {handler.phase} and is not built yet."
    cfg = get_settings()
    by_key = {i.key: i for i in INTEGRATIONS}
    needed = [by_key[resolve(k, cfg)] for k in handler.requires]
    not_ready = [i.name for i in needed if integration_status(i, cfg)["status"] != "ready"]
    if not_ready:
        return "not_connected", "Required integration not ready: " + ", ".join(not_ready)
    if handler.is_paid(cfg.llm_provider):
        if spend_today(db) >= Decimal(str(settings["max_daily_budget_usd"])):
            return "budget_exceeded", "Daily API budget reached."
        if spend_this_month(db) >= Decimal(str(settings["max_monthly_budget_usd"])):
            return "budget_exceeded", "Monthly API budget reached."
    return None


def execute(db: Session, ex: AgentExecution, registry: dict[str, BaseAgent] | None = None) -> AgentExecution:
    """Run one claimed stage and persist the outcome. Commits."""
    registry = registry or REGISTRY
    run = ex.run
    handler = registry.get(ex.stage)
    settings = settings_service.get_all(db)
    t0 = time.monotonic()

    def finish(status: str) -> None:
        ex.status = status
        ex.finished_at = utcnow()
        ex.duration_ms = int((time.monotonic() - t0) * 1000)
        ex.locked_by = None

    if handler is None:
        finish("failed")
        ex.error = f"No handler registered for stage {ex.stage}"
        _fail_run(db, run, ex.error)
        db.commit()
        return ex

    blocked = _preflight(db, ex, handler, settings)
    if blocked:
        status, reason = blocked
        ex.attempt = max(ex.attempt - 1, 0)  # a blocked check is not a real attempt
        finish(status)
        ex.error = reason
        _add_log(db, ex, "warn", reason)
        run.status, run.error = "blocked", reason
        db.commit()
        return ex

    ctx = StageContext(db=db, run=run, execution=ex, settings=settings,
                       log=lambda level, msg: _add_log(db, ex, level, msg))
    try:
        result = handler.run(ctx)
        if not isinstance(result, StageResult):
            raise PermanentError(f"{handler.name} returned {type(result).__name__}, expected StageResult")
    except WaitForExternal as e:
        db.rollback()
        ex = db.get(AgentExecution, ex.id)
        ex.attempt = max(ex.attempt - 1, 0)  # waiting is not a failed attempt
        finish("retrying")
        ex.next_attempt_at = utcnow() + timedelta(seconds=e.retry_in)
        ex.error = str(e)
        _add_log(db, ex, "info", f"{e} - checking again in {e.retry_in // 60} min")
        db.commit()
        return ex
    except (NotImplementedYet, BudgetExceeded) as e:
        db.rollback()
        ex = db.get(AgentExecution, ex.id)
        ex.attempt = max(ex.attempt - 1, 0)
        finish("not_implemented" if isinstance(e, NotImplementedYet) else "budget_exceeded")
        ex.error = str(e)
        _add_log(db, ex, "warn", str(e))
        ex.run.status, ex.run.error = "blocked", str(e)
        db.commit()
        return ex
    except Exception as e:  # noqa: BLE001 - every failure must be recorded
        db.rollback()
        ex = db.get(AgentExecution, ex.id)
        permanent = isinstance(e, PermanentError)
        msg = f"{type(e).__name__}: {e}"
        ex.error = msg
        if not permanent and ex.attempt < ex.max_attempts:
            delay = min(RETRY_BASE_SECONDS * 2 ** (ex.attempt - 1), RETRY_MAX_SECONDS)
            finish("retrying")
            ex.next_attempt_at = utcnow() + timedelta(seconds=delay)
            _add_log(db, ex, "warn", f"{msg} - retrying in {delay}s")
        else:
            finish("failed")
            reason = "permanent error" if permanent else f"failed after {ex.attempt} attempts"
            _add_log(db, ex, "error", f"{msg} ({reason})")
            _fail_run(db, ex.run, f"{ex.stage}: {msg}")
        db.commit()
        return ex

    # Success
    finish("succeeded")
    ex.output = result.output
    ex.cost_usd = result.cost_usd
    ex.error = None
    outputs = dict(run.context.get("outputs", {}))
    outputs[ex.stage] = result.output
    run.context = {**run.context, "outputs": outputs}
    _add_log(db, ex, "info", f"Succeeded in {ex.duration_ms} ms")

    if result.rework_stage:
        _send_back(db, run, ex, result.rework_stage, result.rework_reason or "")
    else:
        _advance(db, run, ex, settings)
    db.commit()
    return ex


def _fail_run(db: Session, run: PipelineRun, reason: str) -> None:
    run.status, run.error, run.finished_at = "failed", reason, utcnow()
    for other in run.executions:
        if other.status == "waiting":
            other.status = "cancelled"


def _advance(db: Session, run: PipelineRun, ex: AgentExecution, settings: dict) -> None:
    nxt = next((e for e in run.executions if e.sequence == ex.sequence + 1), None)
    if nxt is None:
        run.status, run.finished_at, run.current_stage = "succeeded", utcnow(), None
        return
    run.current_stage = nxt.stage
    if nxt.stage in APPROVAL_GATED_STAGES and not settings.get("auto_publish", False):
        run.status = "awaiting_approval"
        if run.video_id:
            db.query(Video).filter(Video.id == run.video_id).update({"status": "awaiting_approval"})
        if settings.get("auto_review", False):
            decision = auto_review_run(db, run, settings)
            if decision:
                _add_log(db, nxt, "info", f"Publishing {decision} automatically from the QC score")
                return
        _add_log(db, nxt, "info", "Waiting for human approval before publishing")
        return
    nxt.status = "pending"


def _send_back(db: Session, run: PipelineRun, ex: AgentExecution, target: str, reason: str) -> None:
    loops = int(run.context.get("rework_loops", 0)) + 1
    target_ex = next((e for e in run.executions if e.stage == target), None)
    if target_ex is None or target_ex.sequence >= ex.sequence:
        _fail_run(db, run, f"{ex.stage} requested rework of invalid stage {target}")
        return
    if loops > MAX_REWORK_LOOPS:
        _add_log(db, ex, "error", f"Rework limit ({MAX_REWORK_LOOPS}) reached: {reason}")
        video = db.get(Video, run.video_id) if run.video_id else None
        if ex.stage == "quality_control" and video is not None and settings_service.get(db, "auto_review"):
            note = (f"Auto-rejected: QC score {video.qc_score or 0:g} stayed below the "
                    f"{settings_service.get(db, 'min_quality_score')} threshold after {MAX_REWORK_LOOPS} automatic fixes. {reason}")
            video.decision_note, video.status = note[:2000], "rejected"
            for other in run.executions:
                if other.status == "waiting":
                    other.status = "cancelled"
            run.status, run.error, run.finished_at = "cancelled", note[:2000], utcnow()
            audit.record(db, AUTO_ACTOR, "video.rejected", "video", video.id, note=note[:2000])
            return
        _fail_run(db, run, f"Rejected by {ex.stage} after {MAX_REWORK_LOOPS} correction loops: {reason}")
        return
    run.context = {**run.context, "rework_loops": loops, "rework_reason": reason}
    for e in run.executions:
        if target_ex.sequence <= e.sequence <= ex.sequence:
            e.status = "pending" if e.id == target_ex.id else "waiting"
            e.attempt, e.next_attempt_at = 0, None
    run.current_stage = target
    _add_log(db, ex, "warn", f"Sent back to {target} (loop {loops}/{MAX_REWORK_LOOPS}): {reason}")


def recover_stale(db: Session, timeout_seconds: int) -> int:
    """Re-queue stages left `running` by a worker that stopped heartbeating."""
    from app.models import WorkerHeartbeat

    cutoff = utcnow() - timedelta(seconds=timeout_seconds)
    alive = {w.worker_id for w in db.scalars(select(WorkerHeartbeat).where(WorkerHeartbeat.last_seen >= cutoff))}
    stale = [e for e in db.scalars(select(AgentExecution).where(AgentExecution.status == "running"))
             if e.locked_by not in alive]
    for e in stale:
        _add_log(db, e, "warn", f"Worker {e.locked_by} stopped responding; re-queued")
        e.status, e.locked_by = ("retrying", None) if e.attempt < e.max_attempts else ("failed", None)
        if e.status == "failed":
            e.error = "Worker died during final attempt"
            _fail_run(db, e.run, f"{e.stage}: worker died")
    db.commit()
    return len(stale)
