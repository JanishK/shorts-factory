"""Approval gate decided by QC score: >= threshold approved, below rejected."""
import pytest
from sqlalchemy import select

from app import settings_service
from app.models import AgentExecution, AuditLog, PipelineRun, TrendingTopic, Video, VideoIdea
from app.orchestrator import engine
from app.orchestrator.base import StageResult
from tests.test_engine import OK, Rework, drain, fake_registry


class Scored(OK):
    """Stands in for the Scriptwriter: creates the run's video with a given QC score."""

    def __init__(self, score):
        super().__init__("scriptwriter")
        self.score = score

    def run(self, ctx):
        v = Video(video_idea_id=ctx.run.video_idea_id, status="qc_passed", qc_score=self.score)
        ctx.db.add(v)
        ctx.db.flush()
        ctx.run.video_id = v.id
        return StageResult(output={"video_id": v.id})


@pytest.fixture
def auto(db):
    settings_service.update(db, {"auto_review": True}, "test")
    db.commit()


_n = [0]


def new_idea(db):
    _n[0] += 1
    t = TrendingTopic(title=f"Topic {_n[0]}", dedupe_key=f"topic-{_n[0]}", source_platform="rss")
    db.add(t)
    db.flush()
    i = VideoIdea(topic_id=t.id, title=f"Idea {_n[0]}", status="approved")
    db.add(i)
    db.commit()
    return i


def produce(db, score, reg=None):
    run = engine.create_run(db, "production", video_idea_id=new_idea(db).id)
    db.commit()
    drain(db, reg or fake_registry(scriptwriter=Scored(score)))
    db.refresh(run)
    return run, db.get(Video, run.video_id)


def test_defaults_are_on_and_80():
    assert settings_service.SPECS["auto_review"].default is True
    assert settings_service.SPECS["min_quality_score"].default == 80


def test_score_at_threshold_is_approved_and_published(db, auto):
    run, v = produce(db, 80)
    assert run.status == "succeeded"  # went on through the publishing stage
    assert v.status == "approved" and v.approved_at is not None
    assert v.decision_note.startswith("Auto-approved") and "80" in v.decision_note
    assert db.scalar(select(AuditLog).where(AuditLog.action == "video.approved", AuditLog.actor == "auto-review"))


def test_score_below_threshold_is_rejected_and_never_published(db, auto):
    run, v = produce(db, 79)
    assert run.status == "cancelled" and "below the 80" in run.error
    assert v.status == "rejected" and v.decision_note.startswith("Auto-rejected")
    pub = db.scalar(select(AgentExecution).where(AgentExecution.pipeline_run_id == run.id,
                                                 AgentExecution.stage == "publishing"))
    assert pub.status == "cancelled"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "video.rejected", AuditLog.actor == "auto-review"))


def test_threshold_is_a_setting(db, auto):
    settings_service.update(db, {"min_quality_score": 90}, "test")
    db.commit()
    assert produce(db, 85)[1].status == "rejected"
    assert produce(db, 90)[1].status == "approved"


def test_off_keeps_human_review(db):
    run, v = produce(db, 99)
    assert run.status == "awaiting_approval" and v.status == "awaiting_approval" and v.decision_note is None


def test_video_without_a_score_is_left_for_a_human(db, auto):
    run, v = produce(db, None)
    assert run.status == "awaiting_approval" and v.status == "awaiting_approval"


def test_turning_it_on_decides_videos_already_waiting(db, client):
    good, v_good = produce(db, 92)
    bad, v_bad = produce(db, 60)
    unscored, v_none = produce(db, None)
    assert {good.status, bad.status} == {"awaiting_approval"}
    r = client.patch("/api/settings", json={"auto_review": True})
    assert r.status_code == 200 and r.json()["auto_review_applied"] == {"approved": 1, "rejected": 1, "left_for_you": 1}
    db.expire_all()
    assert db.get(Video, v_good.id).status == "approved"
    assert db.get(Video, v_bad.id).status == "rejected" and db.get(PipelineRun, bad.id).status == "cancelled"
    assert db.get(Video, v_none.id).status == "awaiting_approval"
    drain(db, fake_registry())
    db.expire_all()
    assert db.get(PipelineRun, good.id).status == "succeeded"  # the approved one publishes


def test_changing_the_threshold_re_decides_waiting_videos(db, client):
    run, v = produce(db, 82)
    assert v.status == "awaiting_approval"
    client.patch("/api/settings", json={"auto_review": True, "min_quality_score": 85})
    db.expire_all()
    assert db.get(Video, v.id).status == "rejected"


def test_sweep_does_nothing_when_off(db):
    produce(db, 99)
    assert engine.auto_review_waiting(db) == {}


def test_qc_that_cannot_fix_the_video_ends_in_a_rejection(db, auto):
    reg = fake_registry(scriptwriter=Scored(60), quality_control=Rework("quality_control"))
    run, v = produce(db, 60, reg)
    assert run.status == "cancelled" and run.context["rework_loops"] == 2
    assert v.status == "rejected" and "after 2 automatic fixes" in v.decision_note


def test_qc_failure_stays_a_failure_when_auto_review_is_off(db):
    reg = fake_registry(scriptwriter=Scored(60), quality_control=Rework("quality_control"))
    run, v = produce(db, 60, reg)
    assert run.status == "failed" and v.status != "rejected"
