"""Bootstrap system records truthfully (no fake connected integrations or fake production data)."""
from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import generate_api_key, hash_password, pseudonymize_id
from app.models import (
    ApiKey,
    ConsentRecord,
    Customer,
    CustomerEvent,
    CustomerProfile,
    CustomerSession,
    DataSyncStatus,
    Feature,
    FeatureUsage,
    Invoice,
    Organization,
    PaymentEvent,
    ProviderConnection,
    Subscription,
    SubscriptionHistory,
    SupportInteraction,
    User,
)

DEFAULT_FEATURES = [
    ("dashboard_overview", "Dashboard Overview", "core", "Executive workspace summary", True),
    ("workflow_builder", "Workflow Builder", "automation", "Automated task & alert rules", True),
    ("team_permissions", "Team Permissions", "collaboration", "Role-based access controls", False),
    ("api_keys", "API Keys & Webhooks", "developer", "Programmatic ingestion keys", True),
    ("analytics_export", "Analytics Export", "reporting", "Scheduled CSV/JSON exports", False),
    ("billing_portal", "Billing Portal", "billing", "Subscription & invoice management", False),
    ("help_center", "Help Center", "support", "Documentation & troubleshooting", False),
    ("global_search", "Global Search", "core", "Cross-workspace search", False),
]

DEFAULT_PROVIDERS = [
    ("retainiq_sdk", "RetainIQ Event SDK / API", "awaiting_events", True),
    ("posthog", "PostHog Analytics", "not_configured", False),
    ("stripe", "Stripe Billing Webhooks", "not_configured", False),
    ("hubspot", "HubSpot CRM", "not_configured", False),
]


def bootstrap_workspace(db: Session) -> Tuple[Organization, User, str | None]:
    """Ensure default organization, admin user, features, API key, and truthful provider statuses exist."""
    org = db.execute(select(Organization).where(Organization.slug == "retainiq-default")).scalar_one_or_none()
    if not org:
        org = Organization(
            name=settings.BOOTSTRAP_ORG_NAME,
            slug="retainiq-default",
            plan_tier="growth",
            data_retention_days=settings.EVENT_RETENTION_DAYS,
        )
        db.add(org)
        db.flush()

    admin = db.execute(
        select(User).where(User.email == settings.BOOTSTRAP_ADMIN_EMAIL.lower())
    ).scalar_one_or_none()
    if not admin:
        admin = User(
            org_id=org.id,
            email=settings.BOOTSTRAP_ADMIN_EMAIL.lower(),
            full_name="Workspace Admin",
            hashed_password=hash_password(settings.BOOTSTRAP_ADMIN_PASSWORD),
            role="admin",
            is_active=True,
        )
        db.add(admin)
        db.flush()

    # Seed product feature definitions (metadata only, not fake usage)
    for key, name, category, desc, is_core in DEFAULT_FEATURES:
        exists = db.execute(
            select(Feature).where(Feature.org_id == org.id, Feature.key == key)
        ).scalar_one_or_none()
        if not exists:
            db.add(
                Feature(
                    org_id=org.id,
                    key=key,
                    name=name,
                    category=category,
                    description=desc,
                    is_core=is_core,
                )
            )

    # Seed provider connections truthfully based on actual env configuration
    for provider, display_name, default_status, default_enabled in DEFAULT_PROVIDERS:
        exists = db.execute(
            select(ProviderConnection).where(
                ProviderConnection.org_id == org.id, ProviderConnection.provider == provider
            )
        ).scalar_one_or_none()
        if not exists:
            status = default_status
            enabled = default_enabled
            pub_cfg: Dict[str, object] = {}
            is_test = True

            if provider == "posthog" and settings.POSTHOG_API_KEY:
                status = "not_configured"
                pub_cfg = {"host": settings.POSTHOG_HOST, "note": "Key present in env; verify connection"}
            elif provider == "stripe" and settings.STRIPE_WEBHOOK_SECRET:
                status = "awaiting_events"
                enabled = True
                is_test = settings.STRIPE_TEST_MODE
                pub_cfg = {"mode": "test" if is_test else "live", "webhook_endpoint": "/api/v1/webhooks/stripe"}
            elif provider == "hubspot" and settings.HUBSPOT_ACCESS_TOKEN:
                status = "not_configured"
                pub_cfg = {"base_url": settings.HUBSPOT_BASE_URL, "note": "Token present in env; verify connection"}
            elif provider == "retainiq_sdk":
                pub_cfg = {"endpoint": "/api/v1/events", "sdk": "/retainiq-sdk.js"}

            db.add(
                ProviderConnection(
                    org_id=org.id,
                    provider=provider,
                    display_name=display_name,
                    status=status,
                    is_enabled=enabled,
                    is_test_mode=is_test,
                    config_public=pub_cfg,
                )
            )

        sync_exists = db.execute(
            select(DataSyncStatus).where(
                DataSyncStatus.org_id == org.id, DataSyncStatus.provider == provider
            )
        ).scalar_one_or_none()
        if not sync_exists:
            db.add(DataSyncStatus(org_id=org.id, provider=provider))

    # Ensure at least one default ingestion API key exists for SDK demo convenience
    existing_key = db.execute(
        select(ApiKey).where(ApiKey.org_id == org.id, ApiKey.is_active.is_(True))
    ).scalar_one_or_none()
    created_key: str | None = None
    if not existing_key:
        plaintext, prefix, key_hash = generate_api_key()
        db.add(
            ApiKey(
                org_id=org.id,
                name="Default SDK Ingestion Key",
                key_prefix=prefix,
                key_hash=key_hash,
                scopes="events:write",
            )
        )
        created_key = plaintext

    db.commit()
    return org, admin, created_key


def ensure_org_defaults(db: Session, org: Organization) -> str:
    """Create default features, providers, and an ingestion API key for a newly registered org."""
    for key, name, category, desc, is_core in DEFAULT_FEATURES:
        db.add(Feature(org_id=org.id, key=key, name=name, category=category, description=desc, is_core=is_core))
    for provider, display_name, default_status, default_enabled in DEFAULT_PROVIDERS:
        db.add(
            ProviderConnection(
                org_id=org.id,
                provider=provider,
                display_name=display_name,
                status=default_status,
                is_enabled=default_enabled,
                is_test_mode=True,
                config_public={"endpoint": "/api/v1/events"} if provider == "retainiq_sdk" else {},
            )
        )
        db.add(DataSyncStatus(org_id=org.id, provider=provider))
    plaintext, prefix, key_hash = generate_api_key()
    db.add(
        ApiKey(
            org_id=org.id,
            name="Initial SDK Key",
            key_prefix=prefix,
            key_hash=key_hash,
            scopes="events:write",
        )
    )
    db.flush()
    return plaintext


def populate_labeled_demo_data(db: Session, org_id: str, count: int = 36) -> Dict[str, int]:
    """Explicitly opt-in synthetic dataset CLEARLY tagged data_environment='demo' and is_test_data=True.

    Never called automatically on startup and never mixed silently with production records.
    """
    existing = db.execute(
        select(Customer).where(Customer.org_id == org_id, Customer.data_environment == "demo")
    ).scalars().all()
    if len(existing) >= count:
        return {"customers_created": 0, "events_created": 0, "already_populated": len(existing)}

    rng = random.Random(42)
    now = datetime.now(timezone.utc)
    plans = [
        ("free", 0, 0),
        ("starter", 4900, 1),
        ("pro", 14900, 2),
        ("enterprise", 49900, 3),
    ]
    sources = ["organic_search", "product_hunt", "referral", "paid_search", "partner"]
    countries = ["India", "United States", "United Kingdom", "Germany", "Singapore"]
    feature_keys = [f[0] for f in DEFAULT_FEATURES]

    customers_created = 0
    events_created = 0
    subscriptions_created = 0

    for i in range(1, count + 1):
        ext_id = f"demo_acct_{i:03d}"
        if db.execute(
            select(Customer).where(Customer.org_id == org_id, Customer.external_id == ext_id)
        ).scalar_one_or_none():
            continue

        # Assign distinct lifecycle archetypes so all analytics views shine truthfully
        bucket = i % 6
        if bucket in (0, 1):
            # High-value / Loyal active
            signup_days_ago = rng.randint(60, 220)
            last_active_days = rng.randint(0, 4)
            plan_name, amount_cents, tier_rank = rng.choice(plans[2:])
            sub_status = "active"
            verified_churn = False
            cust_status = "active"
            evt_count = rng.randint(18, 34)
            fail_count = 0
        elif bucket == 2:
            # New customer (recent signup, moderate events)
            signup_days_ago = rng.randint(3, 18)
            last_active_days = rng.randint(0, 5)
            plan_name, amount_cents, tier_rank = rng.choice(plans[:2])
            sub_status = "trialing" if plan_name != "free" else "active"
            verified_churn = False
            cust_status = "new"
            evt_count = rng.randint(3, 9)
            fail_count = 0
        elif bucket == 3:
            # At-risk high-value (declining activity or payment failures)
            signup_days_ago = rng.randint(90, 200)
            last_active_days = rng.randint(16, 32)
            plan_name, amount_cents, tier_rank = rng.choice(plans[2:])
            sub_status = "past_due"
            verified_churn = False
            cust_status = "at_risk"
            evt_count = rng.randint(8, 16)
            fail_count = rng.randint(1, 3)
        elif bucket == 4:
            # Inactive (NOT automatically classified as churned!)
            signup_days_ago = rng.randint(45, 160)
            last_active_days = rng.randint(35, 65)
            plan_name, amount_cents, tier_rank = rng.choice(plans[:2])
            sub_status = "active" if plan_name != "free" else "active"
            verified_churn = False
            cust_status = "inactive"
            evt_count = rng.randint(2, 6)
            fail_count = 0
        else:
            # Verified churned (canceled subscription)
            signup_days_ago = rng.randint(90, 240)
            last_active_days = rng.randint(40, 95)
            plan_name, amount_cents, tier_rank = rng.choice(plans[1:3])
            sub_status = "canceled"
            verified_churn = True
            cust_status = "churned"
            evt_count = rng.randint(5, 14)
            fail_count = rng.randint(0, 2)

        first_seen = now - timedelta(days=signup_days_ago)
        last_seen = now - timedelta(days=last_active_days)
        churned_at = (last_seen + timedelta(days=2)) if verified_churn else None

        cust = Customer(
            org_id=org_id,
            external_id=ext_id,
            pseudonymous_id=pseudonymize_id(ext_id, org_id),
            email_masked=f"u***{i}@demo-example.invalid",
            display_name=f"Demo Account {i:02d}",
            company_name=f"[DEMO] Sample Org {i:02d}",
            status=cust_status,
            verified_churn=verified_churn,
            churned_at=churned_at,
            churn_reason="subscription_canceled" if verified_churn else None,
            acquisition_source=sources[i % len(sources)],
            country=countries[i % len(countries)],
            first_seen_at=first_seen,
            last_seen_at=last_seen,
            consent_analytics=True,
            data_environment="demo",
            is_test_data=True,
        )
        db.add(cust)
        db.flush()
        customers_created += 1

        db.add(
            ConsentRecord(
                org_id=org_id,
                customer_id=cust.id,
                distinct_id=ext_id,
                purpose="product_analytics",
                granted=True,
                policy_version="v1.0-DEMO",
            )
        )

        # Subscription + Billing history
        mrr = amount_cents / 100.0
        months_tenure = max(1, signup_days_ago // 30)
        lifetime_rev = mrr * months_tenure if sub_status != "trialing" else 0.0
        sub_id_ext = f"sub_demo_{i:03d}"
        sub = Subscription(
            org_id=org_id,
            customer_id=cust.id,
            external_subscription_id=sub_id_ext,
            plan_name=plan_name,
            plan_tier_rank=tier_rank,
            billing_interval="month",
            currency="USD",
            amount_cents=amount_cents,
            mrr_amount=mrr,
            status=sub_status,
            cancel_at_period_end=(bucket == 3 and i % 12 == 3),
            cancellation_reason="customer_requested" if verified_churn else None,
            current_period_start=now - timedelta(days=rng.randint(5, 25)),
            current_period_end=now + timedelta(days=rng.randint(3, 25)),
            canceled_at=churned_at,
            last_provider_event_at=last_seen,
            is_test_data=True,
            data_environment="demo",
        )
        db.add(sub)
        db.flush()
        subscriptions_created += 1

        db.add(
            SubscriptionHistory(
                org_id=org_id,
                subscription_id=sub.id,
                customer_id=cust.id,
                change_type="created",
                previous_plan=None,
                new_plan=plan_name,
                previous_mrr=0.0,
                new_mrr=mrr,
                mrr_delta=mrr,
                occurred_at=first_seen,
                is_test_data=True,
            )
        )
        plan_changes = 0
        if tier_rank >= 2 and bucket in (0, 1):
            plan_changes = 1
            db.add(
                SubscriptionHistory(
                    org_id=org_id,
                    subscription_id=sub.id,
                    customer_id=cust.id,
                    change_type="upgraded",
                    previous_plan="starter",
                    new_plan=plan_name,
                    previous_mrr=49.0,
                    new_mrr=mrr,
                    mrr_delta=mrr - 49.0,
                    occurred_at=first_seen + timedelta(days=min(30, signup_days_ago - 2)),
                    is_test_data=True,
                )
            )
        if verified_churn:
            db.add(
                SubscriptionHistory(
                    org_id=org_id,
                    subscription_id=sub.id,
                    customer_id=cust.id,
                    change_type="canceled",
                    previous_plan=plan_name,
                    new_plan=plan_name,
                    previous_mrr=mrr,
                    new_mrr=0.0,
                    mrr_delta=-mrr,
                    occurred_at=churned_at or last_seen,
                    is_test_data=True,
                )
            )

        # Invoices & payment events
        if amount_cents > 0:
            for m in range(min(months_tenure, 4)):
                inv_ts = now - timedelta(days=30 * m + rng.randint(1, 5))
                if inv_ts < first_seen:
                    continue
                inv_failed = m == 0 and fail_count > 0
                inv = Invoice(
                    org_id=org_id,
                    customer_id=cust.id,
                    subscription_id=sub.id,
                    external_invoice_id=f"inv_demo_{i:03d}_{m}",
                    amount_due_cents=amount_cents,
                    amount_paid_cents=0 if inv_failed else amount_cents,
                    currency="USD",
                    status="failed" if inv_failed else "paid",
                    attempt_count=fail_count if inv_failed else 1,
                    issued_at=inv_ts,
                    paid_at=None if inv_failed else inv_ts,
                    is_test_data=True,
                    data_environment="demo",
                )
                db.add(inv)
                db.flush()
                db.add(
                    PaymentEvent(
                        org_id=org_id,
                        customer_id=cust.id,
                        invoice_id=inv.id,
                        provider="stripe",
                        event_type="payment_failed" if inv_failed else "payment_succeeded",
                        amount_cents=amount_cents,
                        currency="USD",
                        failure_reason="insufficient_funds" if inv_failed else None,
                        occurred_at=inv_ts,
                        is_test_data=True,
                    )
                )

        # Events, sessions, feature usage
        session_ids = set()
        login_count = 0
        used_features: Dict[str, Tuple[int, datetime, datetime]] = {}
        support_count = 0

        for e in range(evt_count):
            frac = e / max(1, evt_count - 1)
            ts = first_seen + (last_seen - first_seen) * frac
            sess_id = f"sess_demo_{i:03d}_{e // 3}"
            session_ids.add(sess_id)
            if e == 0:
                ev_name = "user_signed_up"
                page_feat = "/signup"
            elif e % 5 == 1:
                ev_name = "user_logged_in"
                page_feat = "/login"
                login_count += 1
            elif e % 7 == 0 and bucket in (3, 5):
                ev_name = "support_page_opened"
                page_feat = "help_center"
                support_count += 1
                db.add(
                    SupportInteraction(
                        org_id=org_id,
                        customer_id=cust.id,
                        channel="help_center",
                        subject="Billing or workflow assistance",
                        category="billing" if fail_count > 0 else "usage",
                        status="open" if bucket == 3 else "resolved",
                        occurred_at=ts,
                        data_environment="demo",
                    )
                )
            elif e % 4 == 0:
                ev_name = "page_viewed"
                page_feat = "/dashboard"
            else:
                ev_name = "feature_used"
                pool = feature_keys if bucket in (0, 1) else feature_keys[:4]
                page_feat = rng.choice(pool)
                cnt, f_first, f_last = used_features.get(page_feat, (0, ts, ts))
                used_features[page_feat] = (cnt + 1, min(f_first, ts), max(f_last, ts))

            db.add(
                CustomerEvent(
                    org_id=org_id,
                    event_id=f"evt_demo_{i:03d}_{e}_{uuid.uuid4().hex[:6]}",
                    customer_id=cust.id,
                    distinct_id=ext_id,
                    event_name=ev_name,
                    event_timestamp=ts,
                    received_timestamp=ts,
                    session_id=sess_id,
                    page_or_feature=page_feat,
                    properties={"plan": plan_name, "environment": "demo_synthetic"},
                    source="demo_dataset",
                    processing_status="processed",
                    data_environment="demo",
                    is_test_data=True,
                )
            )
            events_created += 1

        for sid in session_ids:
            db.add(
                CustomerSession(
                    org_id=org_id,
                    session_id=sid,
                    customer_id=cust.id,
                    started_at=first_seen,
                    ended_at=last_seen,
                    duration_seconds=rng.randint(120, 960),
                    event_count=3,
                    entry_page="/dashboard",
                    exit_page="/features",
                    source="demo_dataset",
                    data_environment="demo",
                )
            )

        for fk, (cnt, f_first, f_last) in used_features.items():
            db.add(
                FeatureUsage(
                    org_id=org_id,
                    customer_id=cust.id,
                    feature_key=fk,
                    usage_count=cnt,
                    first_used_at=f_first,
                    last_used_at=f_last,
                    data_environment="demo",
                )
            )

        db.add(
            CustomerProfile(
                org_id=org_id,
                customer_id=cust.id,
                current_plan=plan_name,
                mrr_amount=mrr,
                lifetime_revenue=round(lifetime_rev, 2),
                total_events=evt_count,
                total_sessions=len(session_ids),
                total_logins=max(1, login_count),
                distinct_features_used=len(used_features),
                payment_failure_count=fail_count,
                support_ticket_count=support_count,
                plan_change_count=plan_changes,
                days_since_last_activity=float(last_active_days),
                tenure_days=float(signup_days_ago),
                rfm_segment="Pending calculation",
                metadata_json={"synthetic_demo": True},
            )
        )

    db.commit()
    return {
        "customers_created": customers_created,
        "events_created": events_created,
        "subscriptions_created": subscriptions_created,
    }
