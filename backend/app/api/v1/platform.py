"""Data sources monitoring, integrations (PostHog/Stripe/HubSpot), Live SSE, SQL Lab, Privacy/DPDP, and Admin routes."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.analytics.segmentation import recompute_rfm_segments
from app.analytics.sql_lab import SAMPLE_BUSINESS_QUESTIONS, execute_safe_sql
from app.core.deps import get_current_user, require_roles
from app.core.events_bus import event_bus
from app.core.security import decrypt_secret, encrypt_secret
from app.database.seed import populate_labeled_demo_data
from app.database.session import get_db
from app.database.views import APPROVED_ANALYTICAL_VIEWS
from app.integrations.hubspot_client import fetch_hubspot_contacts_and_deals, verify_hubspot_connection
from app.integrations.posthog_client import verify_posthog_connection
from app.ml.pipeline import get_active_model
from app.ml.predictor import score_customers
from app.models import (
    AuditLog,
    ChurnPrediction,
    ConsentRecord,
    Customer,
    CustomerEvent,
    CustomerProfile,
    CustomerSegment,
    CustomerSession,
    DataSyncStatus,
    FeatureUsage,
    Invoice,
    Organization,
    PaymentEvent,
    ProviderConnection,
    RetentionRecommendation,
    Subscription,
    SubscriptionHistory,
    SupportInteraction,
    User,
    WebhookEvent,
)
from app.schemas.all import (
    ConsentUpdateRequest,
    ProviderConfigRequest,
    RetentionPolicyRequest,
    SqlQueryRequest,
)
from app.services.audit import record_audit_log
from app.services.privacy import (
    enforce_event_retention_policy,
    erase_customer_personal_data,
    export_customer_data,
)
from app.services.recommendations import generate_retention_recommendations

router = APIRouter(tags=["Platform & Monitoring"])


def _freshness_label(dt: Optional[datetime]) -> str:
    if not dt:
        return "no_data"
    d = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    mins = (datetime.now(timezone.utc) - d).total_seconds() / 60.0
    if mins <= 10:
        return "live"
    if mins <= 60:
        return "fresh"
    if mins <= 1440:
        return "aging"
    return "stale"


# --- Live SSE stream ---
@router.get("/live/stream")
async def live_event_stream(current_user: User = Depends(get_current_user)):
    return StreamingResponse(
        event_bus.stream(current_user.org_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# --- Data Sources & Monitoring ---
@router.get("/data-sources")
def list_data_sources(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conns = db.execute(
        select(ProviderConnection).where(ProviderConnection.org_id == current_user.org_id)
    ).scalars().all()
    syncs = {
        s.provider: s
        for s in db.execute(select(DataSyncStatus).where(DataSyncStatus.org_id == current_user.org_id)).scalars().all()
    }
    active_model = get_active_model(db)
    webhooks = db.execute(
        select(WebhookEvent)
        .where(WebhookEvent.org_id == current_user.org_id)
        .order_by(WebhookEvent.received_at.desc())
        .limit(12)
    ).scalars().all()

    sources = []
    for c in conns:
        s = syncs.get(c.provider)
        latest = s.latest_event_received_at if s else None
        sources.append(
            {
                "id": c.id,
                "provider": c.provider,
                "display_name": c.display_name,
                "status": c.status,
                "is_enabled": c.is_enabled,
                "is_test_mode": c.is_test_mode,
                "config_public": c.config_public,
                "last_verified_at": c.last_verified_at.isoformat() if c.last_verified_at else None,
                "last_error": c.last_error or (s.last_api_error if s else None),
                "last_successful_sync_at": s.last_successful_sync_at.isoformat() if s and s.last_successful_sync_at else None,
                "latest_event_received_at": latest.isoformat() if latest else None,
                "records_ingested": s.records_ingested if s else 0,
                "records_failed": s.records_failed if s else 0,
                "duplicate_records": s.duplicate_records if s else 0,
                "data_freshness": _freshness_label(latest),
            }
        )

    return {
        "sources": sources,
        "model_status": {
            "has_active_model": active_model is not None,
            "version_tag": active_model.version_tag if active_model else None,
            "algorithm": active_model.algorithm if active_model else None,
            "dataset_type": active_model.dataset_type if active_model else None,
            "trained_at": active_model.trained_at.isoformat() if active_model else None,
        },
        "recent_webhooks": [
            {
                "id": w.id,
                "provider": w.provider,
                "external_event_id": w.external_event_id,
                "event_type": w.event_type,
                "signature_verified": w.signature_verified,
                "processing_status": w.processing_status,
                "is_test_data": w.is_test_data,
                "received_at": w.received_at.isoformat(),
            }
            for w in webhooks
        ],
    }


@router.post("/data-sources/{provider}/configure")
def configure_data_source(
    provider: str,
    payload: ProviderConfigRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if provider not in ("posthog", "stripe", "hubspot"):
        raise HTTPException(status_code=400, detail="Unsupported configurable provider")

    conn = db.execute(
        select(ProviderConnection).where(
            ProviderConnection.org_id == current_user.org_id, ProviderConnection.provider == provider
        )
    ).scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="Provider record not found")

    now = datetime.now(timezone.utc)
    if provider == "posthog":
        host = (payload.host or "https://app.posthog.com").strip()
        api_key = (payload.api_key or "").strip()
        if not api_key:
            raise HTTPException(status_code=422, detail="PostHog project API key is required")
        ok, msg = verify_posthog_connection(api_key, host)
        conn.encrypted_config = encrypt_secret(api_key)
        conn.config_public = {"host": host}
        conn.is_enabled = ok and payload.is_enabled
        conn.status = "connected" if ok else "error"
        conn.last_verified_at = now if ok else None
        conn.last_error = None if ok else msg
    elif provider == "stripe":
        wh_secret = (payload.webhook_secret or "").strip()
        if not wh_secret:
            raise HTTPException(status_code=422, detail="Stripe webhook signing secret is required")
        conn.encrypted_config = encrypt_secret(json.dumps({"webhook_secret": wh_secret}))
        conn.is_test_mode = payload.is_test_mode
        conn.is_enabled = payload.is_enabled
        conn.config_public = {
            "mode": "test" if payload.is_test_mode else "live",
            "webhook_endpoint": "/api/v1/webhooks/stripe",
            "secret_configured": True,
        }
        conn.status = "awaiting_events"
        conn.last_error = None
        msg = "Stripe webhook secret stored securely. Waiting for first verified webhook delivery."
        ok = True
    else:  # hubspot
        token = (payload.access_token or "").strip()
        base_url = (payload.base_url or "https://api.hubapi.com").strip()
        if not token:
            raise HTTPException(status_code=422, detail="HubSpot Private App access token is required")
        ok, msg = verify_hubspot_connection(token, base_url)
        conn.encrypted_config = encrypt_secret(token)
        conn.config_public = {"base_url": base_url}
        conn.is_enabled = ok and payload.is_enabled
        conn.status = "connected" if ok else "error"
        conn.last_verified_at = now if ok else None
        conn.last_error = None if ok else msg

    record_audit_log(
        db,
        org_id=current_user.org_id,
        user_id=current_user.id,
        action="data_source.configured",
        resource_type="provider_connection",
        resource_id=provider,
        details={"status": conn.status, "verified": ok},
    )
    db.commit()
    return {"provider": provider, "status": conn.status, "verified": ok, "message": msg}


@router.post("/data-sources/{provider}/sync")
def sync_data_source(
    provider: str,
    current_user: User = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    conn = db.execute(
        select(ProviderConnection).where(
            ProviderConnection.org_id == current_user.org_id, ProviderConnection.provider == provider
        )
    ).scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="Provider not found")
    sync = db.execute(
        select(DataSyncStatus).where(
            DataSyncStatus.org_id == current_user.org_id, DataSyncStatus.provider == provider
        )
    ).scalar_one_or_none()

    if provider == "hubspot":
        if not conn.encrypted_config:
            raise HTTPException(status_code=400, detail="HubSpot is not configured yet.")
        token = decrypt_secret(conn.encrypted_config)
        base_url = str(conn.config_public.get("base_url") or "https://api.hubapi.com")
        ok, contacts, deals, msg = fetch_hubspot_contacts_and_deals(token, base_url)
        now = datetime.now(timezone.utc)
        if not ok:
            conn.status = "error"
            conn.last_error = msg
            if sync:
                sync.last_api_error = msg
                sync.records_failed += 1
            db.commit()
            raise HTTPException(status_code=502, detail=msg)
        # Upsert synced contacts
        ingested = 0
        for ct in contacts:
            ext_id = f"hs_{ct.get('id')}"
            props = ct.get("properties") or {}
            cust = db.execute(
                select(Customer).where(Customer.org_id == current_user.org_id, Customer.external_id == ext_id)
            ).scalar_one_or_none()
            if not cust:
                from app.core.security import pseudonymize_id

                cust = Customer(
                    org_id=current_user.org_id,
                    external_id=ext_id,
                    pseudonymous_id=pseudonymize_id(ext_id, current_user.org_id),
                    display_name=f"{props.get('firstname', '')} {props.get('lastname', '')}".strip() or ext_id,
                    company_name=props.get("company"),
                    country=props.get("country"),
                    hubspot_contact_id=str(ct.get("id")),
                    acquisition_source="hubspot_crm",
                    status="active",
                    data_environment="production",
                )
                db.add(cust)
                db.flush()
                db.add(CustomerProfile(org_id=current_user.org_id, customer_id=cust.id))
                ingested += 1
        conn.status = "connected"
        conn.last_verified_at = now
        conn.last_error = None
        if sync:
            sync.records_ingested += ingested
            sync.last_successful_sync_at = now
            sync.latest_event_received_at = now
            sync.last_api_error = None
        db.commit()
        return {"provider": "hubspot", "status": "synced", "contacts_fetched": len(contacts), "deals_fetched": len(deals), "message": msg}

    if provider == "retainiq_sdk":
        seg = recompute_rfm_segments(db, current_user.org_id)
        pred = score_customers(db, current_user.org_id) if seg["customers_segmented"] > 0 else {"scored_customers": 0}
        rec = generate_retention_recommendations(db, current_user.org_id) if seg["customers_segmented"] > 0 else {"recommendations_created": 0}
        return {"provider": provider, "status": "recomputed", "segmentation": seg, "predictions": pred, "recommendations": rec}

    raise HTTPException(status_code=400, detail=f"Manual pull sync is not supported for '{provider}'; it operates via push events/webhooks.")


# --- SQL Analytics Lab ---
@router.get("/sql-lab/meta")
def sql_lab_meta(current_user: User = Depends(get_current_user)):
    return {
        "approved_views": APPROVED_ANALYTICAL_VIEWS,
        "sample_questions": SAMPLE_BUSINESS_QUESTIONS,
        "read_only": True,
        "max_rows": 1000,
    }


@router.post("/sql-lab/execute")
def sql_lab_execute(
    payload: SqlQueryRequest,
    current_user: User = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    try:
        return execute_safe_sql(db, current_user.org_id, current_user.id, payload.query, payload.limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# --- Privacy & DPDP Compliance ---
@router.post("/privacy/consent")
def record_consent(
    payload: ConsentUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cust = db.execute(
        select(Customer).where(
            Customer.org_id == current_user.org_id, Customer.external_id == payload.distinct_id
        )
    ).scalar_one_or_none()
    rec = ConsentRecord(
        org_id=current_user.org_id,
        customer_id=cust.id if cust else None,
        distinct_id=payload.distinct_id,
        purpose=payload.purpose,
        granted=payload.granted,
        policy_version=payload.policy_version,
    )
    db.add(rec)
    if cust:
        cust.consent_analytics = payload.granted
    record_audit_log(
        db,
        org_id=current_user.org_id,
        user_id=current_user.id,
        action="privacy.consent_updated",
        resource_type="consent_record",
        resource_id=payload.distinct_id,
        details={"granted": payload.granted, "purpose": payload.purpose},
    )
    db.commit()
    return {"status": "recorded", "distinct_id": payload.distinct_id, "granted": payload.granted}


@router.get("/privacy/customers/{customer_id}/export")
def privacy_export(
    customer_id: str,
    current_user: User = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    try:
        return export_customer_data(db, current_user.org_id, customer_id, current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/privacy/customers/{customer_id}/erase")
def privacy_erase(
    customer_id: str,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    try:
        return erase_customer_personal_data(db, current_user.org_id, customer_id, current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.put("/privacy/retention-policy")
def update_retention_policy(
    payload: RetentionPolicyRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    org = db.get(Organization, current_user.org_id)
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    org.data_retention_days = payload.data_retention_days
    deleted = enforce_event_retention_policy(db, org.id)
    record_audit_log(
        db,
        org_id=org.id,
        user_id=current_user.id,
        action="privacy.retention_policy_updated",
        resource_type="organization",
        resource_id=org.id,
        details={"data_retention_days": payload.data_retention_days, "deleted_expired_events": deleted},
    )
    db.commit()
    return {"data_retention_days": org.data_retention_days, "deleted_expired_events": deleted}


@router.get("/privacy/audit-logs")
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(AuditLog)
        .where(AuditLog.org_id == current_user.org_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    ).scalars().all()
    return {
        "logs": [
            {
                "id": a.id,
                "action": a.action,
                "resource_type": a.resource_type,
                "resource_id": a.resource_id,
                "details": a.details,
                "created_at": a.created_at.isoformat(),
            }
            for a in rows
        ]
    }


# --- Explicit Opt-In Labeled Demo Data Controls ---
@router.post("/admin/demo-data/populate")
def populate_demo_data(
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    stats = populate_labeled_demo_data(db, current_user.org_id, count=36)
    seg = recompute_rfm_segments(db, current_user.org_id, data_env="demo")
    pred = score_customers(db, current_user.org_id, data_env="demo")
    rec = generate_retention_recommendations(db, current_user.org_id, data_env="demo")
    record_audit_log(
        db,
        org_id=current_user.org_id,
        user_id=current_user.id,
        action="admin.demo_data_populated",
        resource_type="demo_dataset",
        details=stats,
    )
    db.commit()
    return {
        "data_environment": "demo",
        "warning": "Synthetic demo records created and strictly labeled data_environment='demo'.",
        "stats": stats,
        "segmentation": seg,
        "predictions": pred,
        "recommendations": rec,
    }


@router.delete("/admin/demo-data/clear")
def clear_demo_data(
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    org_id = current_user.org_id
    demo_custs = db.execute(
        select(Customer.id).where(Customer.org_id == org_id, Customer.data_environment == "demo")
    ).scalars().all()
    if demo_custs:
        db.execute(delete(CustomerEvent).where(CustomerEvent.org_id == org_id, CustomerEvent.data_environment == "demo"))
        db.execute(delete(CustomerSession).where(CustomerSession.org_id == org_id, CustomerSession.data_environment == "demo"))
        db.execute(delete(FeatureUsage).where(FeatureUsage.org_id == org_id, FeatureUsage.data_environment == "demo"))
        db.execute(delete(SupportInteraction).where(SupportInteraction.org_id == org_id, SupportInteraction.data_environment == "demo"))
        db.execute(delete(ChurnPrediction).where(ChurnPrediction.org_id == org_id, ChurnPrediction.data_environment == "demo"))
        db.execute(delete(RetentionRecommendation).where(RetentionRecommendation.org_id == org_id, RetentionRecommendation.data_environment == "demo"))
        db.execute(delete(CustomerSegment).where(CustomerSegment.org_id == org_id, CustomerSegment.data_environment == "demo"))
        db.execute(delete(PaymentEvent).where(PaymentEvent.org_id == org_id, PaymentEvent.customer_id.in_(demo_custs)))
        db.execute(delete(Invoice).where(Invoice.org_id == org_id, Invoice.data_environment == "demo"))
        db.execute(delete(SubscriptionHistory).where(SubscriptionHistory.org_id == org_id, SubscriptionHistory.customer_id.in_(demo_custs)))
        db.execute(delete(Subscription).where(Subscription.org_id == org_id, Subscription.data_environment == "demo"))
        db.execute(delete(CustomerProfile).where(CustomerProfile.org_id == org_id, CustomerProfile.customer_id.in_(demo_custs)))
        db.execute(delete(Customer).where(Customer.org_id == org_id, Customer.id.in_(demo_custs)))
    record_audit_log(
        db,
        org_id=org_id,
        user_id=current_user.id,
        action="admin.demo_data_cleared",
        resource_type="demo_dataset",
        details={"customers_removed": len(demo_custs)},
    )
    db.commit()
    return {"customers_removed": len(demo_custs)}


@router.post("/admin/recompute-intelligence")
def recompute_all(
    current_user: User = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    seg = recompute_rfm_segments(db, current_user.org_id)
    pred = score_customers(db, current_user.org_id) if seg["customers_segmented"] > 0 else {"scored_customers": 0}
    rec = generate_retention_recommendations(db, current_user.org_id) if seg["customers_segmented"] > 0 else {"recommendations_created": 0}
    return {"segmentation": seg, "predictions": pred, "recommendations": rec}
