"""Event validation, deduplication, customer/profile/session upsert, PostHog forwarding, and SSE broadcast."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.events_bus import event_bus
from app.core.security import decrypt_secret, pseudonymize_id
from app.integrations.posthog_client import forward_event_to_posthog
from app.models import (
    Customer,
    CustomerEvent,
    CustomerProfile,
    CustomerSession,
    DataSyncStatus,
    Feature,
    FeatureUsage,
    IngestionLog,
    ProviderConnection,
    SupportInteraction,
)
from app.schemas.all import EventIngestRequest, EventIngestResponse


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _get_or_create_sync(db: Session, org_id: str, provider: str) -> DataSyncStatus:
    sync = db.execute(
        select(DataSyncStatus).where(DataSyncStatus.org_id == org_id, DataSyncStatus.provider == provider)
    ).scalar_one_or_none()
    if not sync:
        sync = DataSyncStatus(org_id=org_id, provider=provider)
        db.add(sync)
        db.flush()
    return sync


def ingest_event(db: Session, org_id: str, payload: EventIngestRequest) -> EventIngestResponse:
    """Validate, deduplicate, persist, aggregate, forward to PostHog if configured, and broadcast SSE."""
    now = datetime.now(timezone.utc)
    actor_id = payload.customer_id or payload.distinct_id
    if not actor_id:
        db.add(
            IngestionLog(
                org_id=org_id,
                source=payload.source,
                event_id=payload.event_id,
                event_name=payload.event_name,
                status="rejected",
                error_detail="Missing both customer_id and distinct_id",
            )
        )
        sync = _get_or_create_sync(db, org_id, "retainiq_sdk")
        sync.records_failed += 1
        db.commit()
        raise ValueError("Either customer_id or distinct_id is required")

    # Deduplicate by (org_id, event_id)
    dup = db.execute(
        select(CustomerEvent).where(
            CustomerEvent.org_id == org_id, CustomerEvent.event_id == payload.event_id
        )
    ).scalar_one_or_none()
    if dup:
        db.add(
            IngestionLog(
                org_id=org_id,
                source=payload.source,
                event_id=payload.event_id,
                event_name=payload.event_name,
                status="duplicate",
            )
        )
        sync = _get_or_create_sync(db, org_id, "retainiq_sdk")
        sync.duplicate_records += 1
        db.commit()
        return EventIngestResponse(
            event_id=payload.event_id,
            status="duplicate",
            customer_id=dup.customer_id,
            received_timestamp=now,
            posthog_forwarded=False,
        )

    event_ts = _ensure_utc(payload.event_timestamp)
    props = dict(payload.properties or {})

    # Upsert customer by external_id
    customer = db.execute(
        select(Customer).where(Customer.org_id == org_id, Customer.external_id == actor_id)
    ).scalar_one_or_none()
    if not customer:
        email_val = props.get("email")
        email_masked: Optional[str] = None
        if isinstance(email_val, str) and "@" in email_val:
            local, dom = email_val.split("@", 1)
            email_masked = f"{local[:1]}***@{dom}"
        customer = Customer(
            org_id=org_id,
            external_id=actor_id,
            pseudonymous_id=pseudonymize_id(actor_id, org_id),
            email_masked=email_masked,
            display_name=str(props.get("display_name") or props.get("name") or actor_id)[:200],
            company_name=str(props.get("company"))[:200] if props.get("company") else None,
            status="new" if payload.event_name == "user_signed_up" else "active",
            acquisition_source=str(props.get("acquisition_source") or props.get("utm_source") or payload.source)[:100],
            country=str(props.get("country"))[:80] if props.get("country") else None,
            first_seen_at=event_ts,
            last_seen_at=event_ts,
            data_environment=payload.data_environment,
            is_test_data=payload.is_test_data or payload.data_environment in ("test", "demo"),
        )
        db.add(customer)
        db.flush()
    else:
        if customer.first_seen_at is None or event_ts < _ensure_utc(customer.first_seen_at):
            customer.first_seen_at = event_ts
        if customer.last_seen_at is None or event_ts > _ensure_utc(customer.last_seen_at):
            customer.last_seen_at = event_ts
        if props.get("country") and not customer.country:
            customer.country = str(props["country"])[:80]
        if customer.status == "inactive" and payload.event_name not in ("user_became_inactive", "user_logged_out"):
            customer.status = "active"

    # Upsert customer profile
    profile = db.execute(
        select(CustomerProfile).where(CustomerProfile.customer_id == customer.id)
    ).scalar_one_or_none()
    if not profile:
        profile = CustomerProfile(
            org_id=org_id,
            customer_id=customer.id,
            current_plan=str(props.get("plan") or "free")[:80],
            rfm_segment="New customers",
        )
        db.add(profile)
        db.flush()

    profile.total_events += 1
    if props.get("plan"):
        profile.current_plan = str(props["plan"])[:80]
    if payload.event_name == "user_logged_in":
        profile.total_logins += 1
    elif payload.event_name in ("subscription_upgraded", "subscription_downgraded"):
        profile.plan_change_count += 1
    elif payload.event_name == "user_became_inactive":
        # Explicitly do NOT mark as churned solely due to inactivity
        if not customer.verified_churn:
            customer.status = "inactive"

    tenure = max(0.0, (now - _ensure_utc(customer.first_seen_at)).total_seconds() / 86400.0)
    recency = max(0.0, (now - _ensure_utc(customer.last_seen_at or event_ts)).total_seconds() / 86400.0)
    profile.tenure_days = round(tenure, 2)
    profile.days_since_last_activity = round(recency, 2)

    # Insert event
    ev = CustomerEvent(
        org_id=org_id,
        event_id=payload.event_id,
        customer_id=customer.id,
        distinct_id=actor_id,
        event_name=payload.event_name,
        event_timestamp=event_ts,
        received_timestamp=now,
        session_id=payload.session_id,
        page_or_feature=payload.page_or_feature,
        properties=props,
        source=payload.source,
        processing_status="processed",
        data_environment=payload.data_environment,
        is_test_data=payload.is_test_data or payload.data_environment in ("test", "demo"),
    )
    db.add(ev)

    # Upsert session
    if payload.session_id:
        sess = db.execute(
            select(CustomerSession).where(
                CustomerSession.org_id == org_id, CustomerSession.session_id == payload.session_id
            )
        ).scalar_one_or_none()
        if not sess:
            sess = CustomerSession(
                org_id=org_id,
                session_id=payload.session_id,
                customer_id=customer.id,
                started_at=event_ts,
                ended_at=event_ts,
                duration_seconds=0,
                event_count=1,
                entry_page=payload.page_or_feature,
                exit_page=payload.page_or_feature,
                source=payload.source,
                data_environment=payload.data_environment,
            )
            db.add(sess)
            profile.total_sessions += 1
        else:
            sess.event_count += 1
            if event_ts < _ensure_utc(sess.started_at):
                sess.started_at = event_ts
            if event_ts > _ensure_utc(sess.ended_at):
                sess.ended_at = event_ts
                sess.exit_page = payload.page_or_feature or sess.exit_page
            sess.duration_seconds = int(
                max(0.0, (_ensure_utc(sess.ended_at) - _ensure_utc(sess.started_at)).total_seconds())
            )

    # Upsert feature usage
    feature_key = None
    if payload.event_name == "feature_used":
        feature_key = str(props.get("feature") or payload.page_or_feature or "general_feature").strip().lower().replace(" ", "_")
    elif payload.event_name == "help_article_viewed":
        feature_key = "help_center"
    elif payload.event_name == "product_searched":
        feature_key = "global_search"
    elif payload.event_name == "subscription_viewed":
        feature_key = "billing_portal"

    if feature_key:
        feat = db.execute(
            select(Feature).where(Feature.org_id == org_id, Feature.key == feature_key)
        ).scalar_one_or_none()
        fu = db.execute(
            select(FeatureUsage).where(
                FeatureUsage.org_id == org_id,
                FeatureUsage.customer_id == customer.id,
                FeatureUsage.feature_key == feature_key,
            )
        ).scalar_one_or_none()
        if not fu:
            fu = FeatureUsage(
                org_id=org_id,
                customer_id=customer.id,
                feature_id=feat.id if feat else None,
                feature_key=feature_key,
                usage_count=1,
                first_used_at=event_ts,
                last_used_at=event_ts,
                data_environment=payload.data_environment,
            )
            db.add(fu)
            profile.distinct_features_used += 1
        else:
            fu.usage_count += 1
            if event_ts > _ensure_utc(fu.last_used_at):
                fu.last_used_at = event_ts

    # Record support interaction when support page or help article opened
    if payload.event_name in ("support_page_opened", "help_article_viewed"):
        db.add(
            SupportInteraction(
                org_id=org_id,
                customer_id=customer.id,
                channel="help_center",
                subject=str(props.get("article") or props.get("title") or payload.event_name)[:240],
                category="support",
                status="open" if payload.event_name == "support_page_opened" else "self_served",
                occurred_at=event_ts,
                data_environment=payload.data_environment,
            )
        )
        profile.support_ticket_count += 1

    # Update ingestion log + sync status + SDK provider connection status
    db.add(
        IngestionLog(
            org_id=org_id,
            source=payload.source,
            event_id=payload.event_id,
            event_name=payload.event_name,
            status="accepted",
        )
    )
    sync = _get_or_create_sync(db, org_id, "retainiq_sdk")
    sync.records_ingested += 1
    sync.last_successful_sync_at = now
    sync.latest_event_received_at = now
    sync.last_api_error = None

    sdk_conn = db.execute(
        select(ProviderConnection).where(
            ProviderConnection.org_id == org_id, ProviderConnection.provider == "retainiq_sdk"
        )
    ).scalar_one_or_none()
    if sdk_conn:
        sdk_conn.status = "connected"
        sdk_conn.is_enabled = True
        sdk_conn.last_verified_at = now
        sdk_conn.last_error = None

    # Optional PostHog forwarding when genuinely configured
    ph_forwarded = False
    ph_conn = db.execute(
        select(ProviderConnection).where(
            ProviderConnection.org_id == org_id, ProviderConnection.provider == "posthog"
        )
    ).scalar_one_or_none()
    if ph_conn and ph_conn.is_enabled and ph_conn.encrypted_config:
        ph_key = decrypt_secret(ph_conn.encrypted_config)
        ph_host = str(ph_conn.config_public.get("host") or "https://app.posthog.com")
        ok, err = forward_event_to_posthog(ph_key, ph_host, actor_id, payload.event_name, props, event_ts.isoformat())
        ph_sync = _get_or_create_sync(db, org_id, "posthog")
        if ok:
            ph_forwarded = True
            ph_sync.records_ingested += 1
            ph_sync.last_successful_sync_at = now
            ph_sync.latest_event_received_at = now
            ph_sync.last_api_error = None
        else:
            ph_sync.records_failed += 1
            ph_sync.last_api_error = err

    db.commit()

    # Broadcast live update to connected SSE dashboards
    event_bus.publish_sync(
        org_id,
        {
            "id": ev.id,
            "event_id": ev.event_id,
            "customer_id": customer.id,
            "distinct_id": actor_id,
            "pseudonymous_id": customer.pseudonymous_id,
            "event_name": ev.event_name,
            "page_or_feature": ev.page_or_feature,
            "source": ev.source,
            "event_timestamp": event_ts.isoformat(),
            "received_timestamp": now.isoformat(),
            "processing_status": "processed",
            "data_environment": ev.data_environment,
            "is_test_data": ev.is_test_data,
        },
    )

    return EventIngestResponse(
        event_id=ev.event_id,
        status="accepted",
        customer_id=customer.id,
        received_timestamp=now,
        posthog_forwarded=ph_forwarded,
    )
