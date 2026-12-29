"""Event ingestion endpoint (POST /api/v1/events) and Stripe webhook receiver."""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, get_ingestion_org
from app.core.security import decrypt_secret
from app.database.session import get_db
from app.integrations.stripe_service import process_stripe_webhook, verify_stripe_signature
from app.models import CustomerEvent, IngestionLog, Organization, ProviderConnection, User
from app.schemas.all import EventBatchIngestRequest, EventIngestRequest, EventIngestResponse
from app.services.ingestion import ingest_event

router = APIRouter(tags=["Ingestion & Webhooks"])


@router.post("/events", response_model=EventIngestResponse, status_code=status.HTTP_202_ACCEPTED)
def capture_event(
    payload: EventIngestRequest,
    auth_ctx: tuple[Organization, Optional[User], str] = Depends(get_ingestion_org),
    db: Session = Depends(get_db),
):
    org, _, _ = auth_ctx
    try:
        return ingest_event(db, org.id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/events/batch", status_code=status.HTTP_202_ACCEPTED)
def capture_event_batch(
    payload: EventBatchIngestRequest,
    auth_ctx: tuple[Organization, Optional[User], str] = Depends(get_ingestion_org),
    db: Session = Depends(get_db),
):
    org, _, _ = auth_ctx
    accepted = 0
    duplicates = 0
    failed = 0
    results = []
    for ev in payload.events:
        try:
            res = ingest_event(db, org.id, ev)
            if res.status == "accepted":
                accepted += 1
            else:
                duplicates += 1
            results.append(res.model_dump())
        except Exception as exc:
            failed += 1
            results.append({"event_id": ev.event_id, "status": "rejected", "error": str(exc)})
    return {"accepted": accepted, "duplicates": duplicates, "failed": failed, "results": results}


@router.get("/events/recent")
def list_recent_events(
    limit: int = Query(default=50, ge=1, le=200),
    event_name: Optional[str] = Query(default=None),
    source: Optional[str] = Query(default=None),
    data_env: Optional[str] = Query(default="all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(CustomerEvent)
        .where(CustomerEvent.org_id == current_user.org_id)
        .order_by(CustomerEvent.received_timestamp.desc())
        .limit(limit)
    )
    if event_name and event_name != "all":
        stmt = stmt.where(CustomerEvent.event_name == event_name)
    if source and source != "all":
        stmt = stmt.where(CustomerEvent.source == source)
    if data_env and data_env != "all":
        stmt = stmt.where(CustomerEvent.data_environment == data_env)

    rows = db.execute(stmt).scalars().all()
    return {
        "count": len(rows),
        "events": [
            {
                "id": e.id,
                "event_id": e.event_id,
                "customer_id": e.customer_id,
                "distinct_id": e.distinct_id,
                "event_name": e.event_name,
                "event_timestamp": e.event_timestamp.isoformat(),
                "received_timestamp": e.received_timestamp.isoformat(),
                "session_id": e.session_id,
                "page_or_feature": e.page_or_feature,
                "properties": e.properties,
                "source": e.source,
                "processing_status": e.processing_status,
                "data_environment": e.data_environment,
                "is_test_data": e.is_test_data,
            }
            for e in rows
        ],
    }


@router.get("/events/logs")
def list_ingestion_logs(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    logs = db.execute(
        select(IngestionLog)
        .where(IngestionLog.org_id == current_user.org_id)
        .order_by(IngestionLog.received_at.desc())
        .limit(limit)
    ).scalars().all()
    return {
        "logs": [
            {
                "id": l.id,
                "source": l.source,
                "event_id": l.event_id,
                "event_name": l.event_name,
                "status": l.status,
                "error_detail": l.error_detail,
                "received_at": l.received_at.isoformat(),
            }
            for l in logs
        ]
    }


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(default="", alias="Stripe-Signature"),
    org_slug: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Receive and verify Stripe webhooks (supports test mode & live mode with org scoping)."""
    raw_body = await request.body()

    # Resolve target organization (explicit slug query param or default workspace)
    if org_slug:
        org = db.execute(select(Organization).where(Organization.slug == org_slug)).scalar_one_or_none()
    else:
        org = db.execute(select(Organization).where(Organization.slug == "retainiq-default")).scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=404, detail="Target organization not found")

    conn = db.execute(
        select(ProviderConnection).where(
            ProviderConnection.org_id == org.id, ProviderConnection.provider == "stripe"
        )
    ).scalar_one_or_none()

    webhook_secret = settings.STRIPE_WEBHOOK_SECRET
    if conn and conn.encrypted_config:
        try:
            cfg = json.loads(decrypt_secret(conn.encrypted_config) or "{}")
            if cfg.get("webhook_secret"):
                webhook_secret = cfg["webhook_secret"]
        except Exception:
            pass

    if not webhook_secret:
        raise HTTPException(
            status_code=400,
            detail="Stripe webhook signing secret is not configured. Configure it in Data Sources or .env.",
        )

    verified, reason = verify_stripe_signature(raw_body, stripe_signature, webhook_secret)
    if not verified:
        raise HTTPException(status_code=400, detail=f"Webhook signature verification failed: {reason}")

    try:
        event_json = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON webhook body")

    try:
        result = process_stripe_webhook(db, org.id, event_json, signature_verified=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return result
