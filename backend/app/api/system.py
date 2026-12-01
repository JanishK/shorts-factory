from fastapi import APIRouter, HTTPException
from sqlalchemy import select, text

from app import audit, settings_service
from app.api.deps import ACTOR, DB
from app.api.serializers import row
from app.config import get_settings
from app.integrations import all_statuses
from app.models import AuditLog, WorkerHeartbeat
from app.orchestrator.engine import auto_review_waiting, spend_this_month, spend_today, utcnow

router = APIRouter(tags=["system"])


@router.get("/health")
def health(db: DB):
    db.execute(text("select 1"))
    cfg = get_settings()
    hbs = db.scalars(select(WorkerHeartbeat)).all()
    alive = [w for w in hbs if (utcnow() - w.last_seen).total_seconds() < cfg.worker_heartbeat_timeout_seconds]
    return {"status": "ok", "database": "ok", "workers_online": len(alive),
            "workers": [row(w) for w in hbs]}


@router.get("/settings")
def get_settings_route(db: DB):
    return {"values": settings_service.get_all(db), "schema": settings_service.describe()}


@router.patch("/settings")
def patch_settings(changes: dict, db: DB):
    try:
        clean = settings_service.update(db, changes, ACTOR)
    except settings_service.SettingsError as e:
        raise HTTPException(422, str(e)) from e
    audit.record(db, ACTOR, "settings.updated", "system_settings", None, **clean)
    db.commit()
    out = {"values": settings_service.get_all(db)}
    if {"auto_review", "min_quality_score"} & set(clean):
        applied = auto_review_waiting(db)  # also applies the rule to videos already waiting
        if applied:
            out["auto_review_applied"] = applied
    return out


@router.get("/integrations")
def integrations():
    return all_statuses(get_settings())


@router.get("/budget")
def budget(db: DB):
    s = settings_service.get_all(db)
    return {"spent_today_usd": float(spend_today(db)), "spent_month_usd": float(spend_this_month(db)),
            "daily_cap_usd": s["max_daily_budget_usd"], "monthly_cap_usd": s["max_monthly_budget_usd"],
            "llm_provider": get_settings().llm_provider}


@router.get("/audit-logs")
def audit_logs(db: DB, limit: int = 100):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 500))).all()
    return [row(r) for r in rows]
