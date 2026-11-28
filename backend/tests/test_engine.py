"""Orchestration engine behaviour, using fake agents in place of the real ones."""
import threading
from datetime import timedelta
from decimal import Decimal

import pytest

from app import settings_service
from app.models import AgentExecution, PipelineRun, VideoIdea, TrendingTopic, WorkerHeartbeat
from app.orchestrator import engine, scheduler
from app.orchestrator.base import BaseAgent, PermanentError, StageResult, TransientError
from app.orchestrator.pipelines import PIPELINES
from app.orchestrator.registry import REGISTRY


class OK(BaseAgent):
    implemented = True

    def __init__(self, key):
        self.key = self.name = key

    def run(self, ctx):
        ctx.log("info", f"{self.key} working")
        return StageResult(output={"stage": self.key, "saw": sorted(ctx.upstream)})


class Flaky(OK):
    def __init__(self, key, fail_times, exc=TransientError):
        super().__init__(key)
        self.fail_times, self.calls, self.exc = fail_times, 0, exc

    def run(self, ctx):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise self.exc("boom")
        return super().run(ctx)


class Rework(OK):
    def run(self, ctx):
        return StageResult(output={"score": 60}, rework_stage="video_production", rework_reason="score 60 < 85")


class Paid(OK):
    uses_paid_api = True

    def run(self, ctx):
        return StageResult(output={}, cost_usd=Decimal("1.50"))


def fake_registry(**overrides):
    reg = {k: OK(k) for k in REGISTRY}
    reg.update(overrides)
    return reg


def drain(db, reg, max_steps=50, worker="w1"):
    """Run the worker loop synchronously, ignoring retry delays."""
    for _ in range(max_steps):
        db.query(AgentExecution).filter(AgentExecution.status == "retrying").update({"next_attempt_at": None})
        db.commit()
        ex = engine.claim_next(db, worker)
        if ex is None:
            return
        engine.execute(db, ex, reg)


def make_idea(db):
    t = TrendingTopic(title="Octopus hearts", dedupe_key="octopus-hearts", source_platform="rss")
    db.add(t)
    db.flush()
    i = VideoIdea(topic_id=t.id, title="Why octopuses have 3 hearts", status="approved")
    db.add(i)
    db.commit()
    return i


def statuses(run):
    return [e.status for e in run.executions]


def test_discovery_run_completes_and_passes_context(db):
    run = engine.create_run(db, "discovery")
    db.commit()
    drain(db, fake_registry())
    db.refresh(run)
    assert run.status == "succeeded"
    assert statuses(run) == ["succeeded"] * 3
    assert run.context["outputs"]["strategist"]["saw"] == ["research", "trend_discovery"]
    assert all(e.logs for e in run.executions)


def test_production_pauses_for_approval_then_publishes(db):
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    reg = fake_registry()
    drain(db, reg)
    db.refresh(run)
    assert run.status == "awaiting_approval"
    assert run.current_stage == "publishing"
    assert run.executions[-1].status == "waiting"

    engine.approve_publishing(db, run.id, "user:test")
    db.commit()
    drain(db, reg)
    db.refresh(run)
    assert run.status == "succeeded"


def test_retry_after_failure_still_reaches_a_working_approval_gate(db):
    idea = make_idea(db)
    bad = Flaky("video_production", fail_times=1, exc=PermanentError)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, fake_registry(video_production=bad))
    db.refresh(run)
    assert run.status == "failed" and run.executions[-1].status == "cancelled"

    failed = next(e for e in run.executions if e.stage == "video_production")
    engine.retry_stage(db, failed.id, "user:test")
    db.commit()
    drain(db, fake_registry(video_production=bad))
    db.refresh(run)
    assert run.status == "awaiting_approval" and run.executions[-1].status == "waiting"
    engine.approve_publishing(db, run.id, "user:test")
    db.commit()
    drain(db, fake_registry())
    db.refresh(run)
    assert run.status == "succeeded"


def test_approving_without_a_waiting_gate_is_a_clean_error(db):
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, fake_registry())
    db.refresh(run)
    run.executions[-1].status = "cancelled"
    db.commit()
    with pytest.raises(engine.PipelineError):
        engine.approve_publishing(db, run.id, "user:test")


def test_auto_publish_skips_gate(db):
    settings_service.update(db, {"auto_publish": True}, "test")
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, fake_registry())
    db.refresh(run)
    assert run.status == "succeeded"


def test_transient_error_retries_then_succeeds(db):
    flaky = Flaky("research", fail_times=2)
    run = engine.create_run(db, "discovery")
    db.commit()
    drain(db, fake_registry(research=flaky))
    db.refresh(run)
    assert run.status == "succeeded"
    research = run.executions[1]
    assert research.attempt == 3 and flaky.calls == 3
    assert any("retrying in" in l.message for l in research.logs)


def test_retry_backoff_is_scheduled(db):
    run = engine.create_run(db, "discovery")
    db.commit()
    ex = engine.claim_next(db, "w1")
    engine.execute(db, ex, fake_registry(trend_discovery=Flaky("trend_discovery", 1)))
    assert ex.status == "retrying"
    assert ex.next_attempt_at > engine.utcnow() + timedelta(seconds=10)
    assert engine.claim_next(db, "w1") is None  # not runnable until backoff elapses


def test_exhausted_retries_fail_run_visibly(db):
    run = engine.create_run(db, "discovery")
    db.commit()
    drain(db, fake_registry(research=Flaky("research", fail_times=99)))
    db.refresh(run)
    assert run.status == "failed"
    assert statuses(run) == ["succeeded", "failed", "cancelled"]
    assert "research" in run.error
    assert run.executions[1].attempt == 3


def test_permanent_error_does_not_retry(db):
    bad = Flaky("trend_discovery", fail_times=99, exc=PermanentError)
    run = engine.create_run(db, "discovery")
    db.commit()
    drain(db, fake_registry(trend_discovery=bad))
    db.refresh(run)
    assert run.status == "failed" and bad.calls == 1


def test_unexpected_exception_is_caught(db):
    class Crash(OK):
        def run(self, ctx):
            raise ZeroDivisionError("oops")

    run = engine.create_run(db, "discovery")
    db.commit()
    drain(db, fake_registry(trend_discovery=Crash("trend_discovery")))
    db.refresh(run)
    assert run.status == "failed" and "ZeroDivisionError" in run.executions[0].error


def test_real_registry_blocks_honestly_without_analytics_access(db):
    run = engine.create_run(db, "analytics")
    db.commit()
    drain(db, REGISTRY)
    db.refresh(run)
    assert run.status == "blocked"
    first = run.executions[0]
    assert first.status == "not_connected"
    assert "YouTube Analytics" in first.error
    assert first.attempt == 0  # a blocked check is not counted as an attempt


def test_missing_integration_blocks_with_reason(db):
    class NeedsClaude(OK):
        requires = ("claude",)

    run = engine.create_run(db, "discovery")
    db.commit()
    drain(db, fake_registry(research=NeedsClaude("research")))
    db.refresh(run)
    assert run.status == "blocked"
    assert run.executions[1].status == "not_connected"
    assert "Claude API" in run.executions[1].error


def test_manual_retry_resumes_blocked_stage(db):
    run = engine.create_run(db, "analytics")
    db.commit()
    drain(db, REGISTRY)
    ex = db.get(PipelineRun, run.id).executions[0]
    engine.retry_stage(db, ex.id, "user:test")
    db.commit()
    drain(db, fake_registry())
    db.refresh(run)
    assert run.status == "succeeded"


def test_disabled_agent_blocks(db):
    from app.models import Agent
    db.query(Agent).filter(Agent.key == "research").update({"enabled": False})
    run = engine.create_run(db, "discovery")
    db.commit()
    drain(db, fake_registry())
    db.refresh(run)
    assert run.executions[1].status == "disabled" and run.status == "blocked"


def test_qc_rework_loop_then_limit(db):
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, fake_registry(quality_control=Rework("quality_control")))
    db.refresh(run)
    assert run.status == "failed"
    assert run.context["rework_loops"] == 2
    assert "correction loops" in run.error


def test_budget_cap_blocks_paid_agents(db):
    settings_service.update(db, {"max_daily_budget_usd": 1.0, "max_monthly_budget_usd": 50.0}, "test")
    db.commit()
    run = engine.create_run(db, "discovery")
    db.commit()
    reg = fake_registry(trend_discovery=Paid("trend_discovery"), research=Paid("research"))
    drain(db, reg)
    db.refresh(run)
    assert run.executions[0].status == "succeeded"
    assert run.executions[1].status == "budget_exceeded"
    assert run.status == "blocked"


def test_cancel_run(db):
    run = engine.create_run(db, "discovery")
    db.commit()
    engine.cancel_run(db, run.id, "user:test")
    db.commit()
    db.refresh(run)
    assert run.status == "cancelled" and set(statuses(run)) == {"cancelled"}
    assert engine.claim_next(db, "w1") is None


def test_concurrent_workers_never_double_claim(db):
    from app.db import SessionLocal
    for _ in range(10):
        engine.create_run(db, "discovery")
    db.commit()
    claimed, lock = [], threading.Lock()

    def worker(n):
        with SessionLocal() as s:
            while (ex := engine.claim_next(s, f"w{n}")) is not None:
                with lock:
                    claimed.append(ex.id)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(claimed) == 10 and len(set(claimed)) == 10


def test_stale_worker_stage_is_requeued(db):
    run = engine.create_run(db, "discovery")
    db.commit()
    ex = engine.claim_next(db, "dead-worker")
    db.add(WorkerHeartbeat(worker_id="dead-worker", last_seen=engine.utcnow() - timedelta(minutes=5)))
    db.commit()
    assert engine.recover_stale(db, 30) == 1
    db.refresh(ex)
    assert ex.status == "retrying"


def test_scheduler_respects_autopilot_and_target(db):
    assert scheduler.tick(db) == []  # autopilot off by default
    settings_service.update(db, {"autopilot_enabled": True, "daily_video_target": 1}, "test")
    db.commit()
    make_idea(db)
    created = scheduler.tick(db)
    kinds = sorted(db.get(PipelineRun, i).kind for i in created)
    assert kinds == ["discovery", "production"]
    assert scheduler.tick(db) == []  # discovery active, target reached


def test_pipeline_definitions_cover_all_agents():
    stages = {s for v in PIPELINES.values() for s in v}
    assert stages == set(REGISTRY)


def test_zero_budget_blocks_any_paid_call(db):
    run = engine.create_run(db, "discovery")
    db.commit()
    drain(db, fake_registry(trend_discovery=Paid("trend_discovery")))
    db.refresh(run)
    assert run.executions[0].status == "budget_exceeded"
