from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db import get_db

DB = Annotated[Session, Depends(get_db)]

# Phase 1 is single-operator and runs on your own machine. Authentication for
# the dashboard is on the Phase 4 list (before anything is exposed publicly).
ACTOR = "user:owner"
