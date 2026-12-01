"""Assembly-line behaviour: lanes, concurrency caps and oldest-run-first claiming."""
import threading
import time

from sqlalchemy import select

from app import worker
from app.config import get_settings
from app.models import AgentExecution
from app.orchestrator import engine
from app.orchestrator.pipelines import DEFAULT_LANE_CAPS, LANES, PIPELINES


def _ready(db, stage):
    return db.scalars(select(AgentExecution).where(AgentExecution.stage == stage)).all()


def test_every_stage_has_a_lane_and_heavy_lanes_are_capped_at_one():
    listed = [s for stages in LANES.values() for s in stages]
    assert len(listed) == len(set(listed))
    assert all(s in listed for stages in PIPELINES.values() for s in stages)
    assert DEFAULT_LANE_CAPS["llm"] == 1 and DEFAULT_LANE_CAPS["render"] == 1
    cfg = get_settings()
    assert worker.lane_caps(cfg) == DEFAULT_LANE_CAPS


def test_lane_only_claims_its_own_stages(db):
    engine.create_run(db, "discovery")      # first stage: trend_discovery (light lane)
    db.commit()
    assert engine.claim_next(db, "w", lane="llm") is None
    assert engine.claim_next(db, "w", lane="render") is None
    ex = engine.claim_next(db, "w", lane="light")
    assert ex is not None and ex.stage == "trend_discovery"


def test_slow_lane_does_not_block_fast_lane(db):
    # Video A is waiting for an LLM stage (busy), video B is ready for a light stage.
    a = engine.create_run(db, "production", video_idea_id=_idea(db))   # scriptwriter -> llm
    b = engine.create_run(db, "discovery")                              # trend_discovery -> light
    db.commit()
    busy = engine.claim_next(db, "w", lane="llm")
    assert busy.pipeline_run_id == a.id and busy.stage == "scriptwriter"  # llm lane now occupied
    other = engine.claim_next(db, "w", lane="light")
    assert other.pipeline_run_id == b.id  # fast lane proceeds without waiting for the LLM


def test_oldest_run_is_served_first_within_a_lane(db):
    r1 = engine.create_run(db, "discovery")
    r2 = engine.create_run(db, "discovery")
    db.commit()
    assert engine.claim_next(db, "w", lane="light").pipeline_run_id == r1.id
    assert engine.claim_next(db, "w", lane="light").pipeline_run_id == r2.id


def test_lane_workers_never_double_claim_and_run_in_parallel(db):
    from app.db import SessionLocal
    for _ in range(6):
        engine.create_run(db, "discovery")
    db.commit()
    claimed, lock, active, peak = [], threading.Lock(), [0], [0]

    def station(n):
        with SessionLocal() as s:
            while (ex := engine.claim_next(s, f"w{n}", lane="light")) is not None:
                with lock:
                    claimed.append(ex.id)
                    active[0] += 1
                    peak[0] = max(peak[0], active[0])
                time.sleep(0.05)
                with lock:
                    active[0] -= 1

    threads = [threading.Thread(target=station, args=(n,)) for n in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(claimed) == 6 and len(set(claimed)) == 6
    assert peak[0] > 1  # stages really overlapped


def _idea(db):
    from tests.test_engine import make_idea
    return make_idea(db).id
