"""Background asyncio worker for periodic RFM segmentation, churn scoring, recommendations, and retention cleanup."""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from app.analytics.segmentation import recompute_rfm_segments
from app.core.config import settings
from app.database.session import SessionLocal
from app.ml.predictor import score_customers
from app.models import Organization
from app.services.privacy import enforce_event_retention_policy
from app.services.recommendations import generate_retention_recommendations

logger = logging.getLogger("retainiq.worker")


def run_intelligence_cycle(org_id: str) -> dict:
    db = SessionLocal()
    try:
        seg = recompute_rfm_segments(db, org_id)
        pred = score_customers(db, org_id) if seg["customers_segmented"] > 0 else {"scored_customers": 0}
        rec = generate_retention_recommendations(db, org_id) if seg["customers_segmented"] > 0 else {"recommendations_created": 0}
        deleted = enforce_event_retention_policy(db, org_id)
        return {"segmentation": seg, "predictions": pred, "recommendations": rec, "retention_deleted": deleted}
    finally:
        db.close()


async def background_worker_loop() -> None:
    if not settings.WORKER_ENABLED:
        return
    # Initial delay so server finishes startup cleanly
    await asyncio.sleep(10)
    while True:
        try:
            db = SessionLocal()
            try:
                orgs = db.execute(select(Organization.id).where(Organization.is_active.is_(True))).scalars().all()
            finally:
                db.close()
            for oid in orgs:
                await asyncio.to_thread(run_intelligence_cycle, oid)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Background intelligence cycle failed: %s", exc)
        await asyncio.sleep(max(30, settings.WORKER_INTERVAL_SECONDS))
