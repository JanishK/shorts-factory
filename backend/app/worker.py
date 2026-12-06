"""Background worker: heartbeats, autopilot ticks, and stage execution.

Run with:  python -m app.worker
Several workers can run at once; stage claiming is lock-safe.
"""
import logging
import os
import signal
import socket
import threading
import time

from sqlalchemy.dialects.postgresql import insert

from app.config import get_settings
from app.db import SessionLocal
from app.models import WorkerHeartbeat
from app.orchestrator import engine, scheduler
from app.orchestrator.pipelines import LANES

log = logging.getLogger("worker")
_running = True


def _stop(*_):
    global _running
    _running = False


def heartbeat(worker_id: str, current: int | None = None) -> None:
    with SessionLocal() as db:
        stmt = insert(WorkerHeartbeat).values(worker_id=worker_id, last_seen=engine.utcnow(),
                                              current_execution_id=current, info={"pid": os.getpid()})
        stmt = stmt.on_conflict_do_update(index_elements=["worker_id"],
                                          set_={"last_seen": stmt.excluded.last_seen,
                                                "current_execution_id": stmt.excluded.current_execution_id})
        db.execute(stmt)
        db.commit()


def lane_caps(cfg) -> dict[str, int]:
    return {lane: max(0, int(getattr(cfg, f"lane_{lane}_concurrency"))) for lane in LANES}


def lane_loop(worker_id: str, lane: str, slot: int, poll: float) -> None:
    """One assembly-line station: pulls the next job of its lane as soon as it is free."""
    wid = f"{worker_id}/{lane}{slot}"
    while _running:
        try:
            with SessionLocal() as db:
                ex = engine.claim_next(db, worker_id, lane=lane)
                if ex is None:
                    time.sleep(poll)
                    continue
                log.info("%s picked %s of run %s", wid, ex.stage, ex.pipeline_run_id)
                engine.execute(db, ex)
        except Exception:  # keep the station alive; the failure is logged
            log.exception("lane %s error", wid)
            time.sleep(poll)


def main() -> None:
    cfg = get_settings()
    logging.basicConfig(level=cfg.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    worker_id = f"{socket.gethostname()}-{os.getpid()}"
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    caps = lane_caps(cfg)
    log.info("worker %s started, lanes %s", worker_id, caps)
    threads = [threading.Thread(target=lane_loop, args=(worker_id, lane, i, cfg.worker_poll_seconds),
                                name=f"{lane}{i}", daemon=True)
               for lane, n in caps.items() for i in range(n)]
    for t in threads:
        t.start()
    last_tick = 0.0
    while _running:
        try:
            heartbeat(worker_id)
            if time.monotonic() - last_tick > 60:
                with SessionLocal() as db:
                    engine.recover_stale(db, cfg.worker_heartbeat_timeout_seconds)
                    applied = engine.auto_review_waiting(db)
                    if applied and (applied["approved"] or applied["rejected"]):
                        log.info("auto review decided waiting videos: %s", applied)
                    try:
                        from app import settings_service, tiktok
                        tiktok.post_due(db, settings_service.get_all(db))
                    except Exception:
                        log.exception("tiktok posting error")
                    created = scheduler.tick(db)
                    if created:
                        log.info("autopilot created runs %s", created)
                last_tick = time.monotonic()
        except Exception:
            log.exception("worker loop error")
        time.sleep(cfg.worker_poll_seconds)
    for t in threads:
        t.join(timeout=30)
    log.info("worker %s stopped", worker_id)


if __name__ == "__main__":
    main()
