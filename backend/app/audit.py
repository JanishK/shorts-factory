from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog


def record(db: Session, actor: str, action: str, entity_type: str | None = None,
           entity_id: int | None = None, **details: Any) -> None:
    db.add(AuditLog(actor=actor, action=action, entity_type=entity_type, entity_id=entity_id, details=details))
