from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db import get_db

DB = Annotated[Session, Depends(get_db)]

# Single operator. Login (when DASHBOARD_PASSWORD is set) is enforced app-wide
# in app/api/auth.py; every action is audited under this actor.
ACTOR = "user:owner"
