"""RetainIQ FastAPI application entrypoint."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.models  # noqa: F401 - register ORM models
from app.api.v1.router import api_router
from app.core.config import settings
from app.database.seed import bootstrap_workspace
from app.database.session import Base, SessionLocal, engine
from app.database.views import ensure_analytical_views
from app.workers.scheduler import background_worker_loop

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("retainiq")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Initializing RetainIQ database schema and analytical views...")
    Base.metadata.create_all(bind=engine)
    ensure_analytical_views(engine)

    db = SessionLocal()
    try:
        org, admin, created_key = bootstrap_workspace(db)
        logger.info("Workspace ready: %s (admin=%s)", org.slug, admin.email)
        if created_key:
            logger.info("Initial SDK ingestion API key generated (store safely): %s", created_key[:18] + "...")
    finally:
        db.close()

    worker_task = None
    if settings.WORKER_ENABLED:
        worker_task = asyncio.create_task(background_worker_loop())

    try:
        yield
    finally:
        if worker_task:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="RetainIQ API",
    description="Real-Time Customer Retention & Churn Intelligence Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "database_dialect": engine.dialect.name,
        "env": settings.APP_ENV,
    }
