import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import content, insights, orchestration, system
from app.config import get_settings

cfg = get_settings()
logging.basicConfig(level=cfg.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(title="Shorts Factory API", version="0.1.0",
              description="Autonomous YouTube Shorts production system - Phase 1 foundation")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in cfg.cors_origins.split(",") if o.strip()],
                   allow_methods=["*"], allow_headers=["*"])

for r in (system.router, orchestration.router, content.router, insights.router):
    app.include_router(r, prefix="/api")
