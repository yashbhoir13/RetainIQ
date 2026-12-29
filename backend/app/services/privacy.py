"""Privacy, consent, retention, and right-to-erasure controls aligned with India DPDP principles."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (
    ChurnPrediction,
    ConsentRecord,
    Customer,
    CustomerEvent,
    CustomerProfile,
    CustomerSegment,
    CustomerSession,
    FeatureUsage,
    Organization,
    RetentionRecommendation,
    SupportInteraction,
)
from app.services.audit import record_audit_log


def export_customer_data(db: Session, org_id: str, customer_id: str, actor_user_id: str) -> Dict[str, Any]:
    cust = db.execute(
        select(Customer).where(Customer.org_id == org_id, Customer.id == customer_id)
    ).scalar_one_or_none()
    if not cust:
        raise ValueError("Customer not found")

    profile = db.execute(
        select(CustomerProfile).where(CustomerProfile.customer_id == cust.id)
    ).scalar_one_or_none()
    events = db.execute(
        select(CustomerEvent).where(CustomerEvent.org_id == org_id, CustomerEvent.customer_id == cust.id).limit(500)
    ).scalars().all()
    consents = db.execute(
        select(ConsentRecord).where(ConsentRecord.org_id == org_id, ConsentRecord.customer_id == cust.id)
    ).scalars().all()

    record_audit_log(
        db,
        org_id=org_id,
        user_id=actor_user_id,
        action="privacy.data_export",
        resource_type="customer",
        resource_id=cust.id,
    )
    db.commit()

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "customer": {
            "id": cust.id,
            "pseudonymous_id": cust.pseudonymous_id,
            "status": cust.status,
            "country": cust.country,
            "consent_analytics": cust.consent_analytics,
            "first_seen_at": cust.first_seen_at.isoformat() if cust.first_seen_at else None,
            "last_seen_at": cust.last_seen_at.isoformat() if cust.last_seen_at else None,
        },
        "profile": {
            "current_plan": profile.current_plan if profile else None,
            "total_events": profile.total_events if profile else 0,
            "total_sessions": profile.total_sessions if profile else 0,
        },
        "events_count": len(events),
        "events": [
            {
                "event_id": e.event_id,
                "event_name": e.event_name,
                "event_timestamp": e.event_timestamp.isoformat(),
                "page_or_feature": e.page_or_feature,
            }
            for e in events
        ],
        "consent_records": [
            {"purpose": c.purpose, "granted": c.granted, "policy_version": c.policy_version}
            for c in consents
        ],
    }


def erase_customer_personal_data(db: Session, org_id: str, customer_id: str, actor_user_id: str) -> Dict[str, Any]:
    """DPDP Right-to-Erasure: anonymize identifiers and delete raw events/interactions."""
    cust = db.execute(
        select(Customer).where(Customer.org_id == org_id, Customer.id == customer_id)
    ).scalar_one_or_none()
    if not cust:
        raise ValueError("Customer not found")

    deleted_events = db.execute(
        delete(CustomerEvent).where(CustomerEvent.org_id == org_id, CustomerEvent.customer_id == cust.id)
    ).rowcount or 0
    db.execute(delete(CustomerSession).where(CustomerSession.org_id == org_id, CustomerSession.customer_id == cust.id))
    db.execute(delete(FeatureUsage).where(FeatureUsage.org_id == org_id, FeatureUsage.customer_id == cust.id))
    db.execute(delete(SupportInteraction).where(SupportInteraction.org_id == org_id, SupportInteraction.customer_id == cust.id))
    db.execute(delete(CustomerSegment).where(CustomerSegment.org_id == org_id, CustomerSegment.customer_id == cust.id))
    db.execute(delete(ChurnPrediction).where(ChurnPrediction.org_id == org_id, ChurnPrediction.customer_id == cust.id))
    db.execute(
        delete(RetentionRecommendation).where(
            RetentionRecommendation.org_id == org_id, RetentionRecommendation.customer_id == cust.id
        )
    )

    cust.external_id = f"erased_{cust.id[:12]}"
    cust.email_masked = None
    cust.display_name = "Erased User"
    cust.company_name = None
    cust.country = None
    cust.region = None
    cust.consent_analytics = False
    cust.status = "anonymized"

    record_audit_log(
        db,
        org_id=org_id,
        user_id=actor_user_id,
        action="privacy.right_to_erasure",
        resource_type="customer",
        resource_id=cust.id,
        details={"deleted_events": deleted_events},
    )
    db.commit()
    return {"customer_id": cust.id, "status": "anonymized", "deleted_events": deleted_events}


def enforce_event_retention_policy(db: Session, org_id: str) -> int:
    org = db.get(Organization, org_id)
    if not org:
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=org.data_retention_days)
    deleted = db.execute(
        delete(CustomerEvent).where(CustomerEvent.org_id == org_id, CustomerEvent.event_timestamp < cutoff)
    ).rowcount or 0
    if deleted > 0:
        record_audit_log(
            db,
            org_id=org_id,
            action="privacy.retention_cleanup",
            resource_type="customer_events",
            details={"deleted_rows": deleted, "retention_days": org.data_retention_days},
        )
    db.commit()
    return deleted
