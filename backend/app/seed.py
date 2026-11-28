"""Idempotent bootstrap: owner user, default channel row, agent rows."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Agent, Channel, User
from app.orchestrator.registry import REGISTRY


def seed(db: Session) -> None:
    for a in REGISTRY.values():
        row = db.scalar(select(Agent).where(Agent.key == a.key))
        if row is None:
            db.add(Agent(key=a.key, name=a.name, description=a.description, phase=a.phase))
        else:
            row.name, row.description, row.phase = a.name, a.description, a.phase
    user = db.scalar(select(User).limit(1))
    if user is None:
        user = User(email="owner@localhost", display_name="Owner", role="owner")
        db.add(user)
        db.flush()
    if db.scalar(select(Channel).limit(1)) is None:
        db.add(Channel(user_id=user.id, name="My Shorts Channel", platform="youtube"))
    db.commit()


if __name__ == "__main__":
    from app.db import SessionLocal

    with SessionLocal() as s:
        seed(s)
    print("seeded")
