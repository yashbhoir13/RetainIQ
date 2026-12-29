"""Transparent, rule-based retention recommendation engine requiring explicit human approval."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Customer,
    CustomerEvent,
    CustomerProfile,
    CustomerSegment,
    Feature,
    FeatureUsage,
    RetentionRecommendation,
    Subscription,
)


def _utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def generate_retention_recommendations(
    db: Session, org_id: str, data_env: Optional[str] = None
) -> Dict[str, Any]:
    """Evaluate transparent business rules against observed records.

    NEVER sends emails, messages, discounts, or modifies subscriptions automatically.
    All generated recommendations default to status='Pending' with requires_human_approval=True.
    """
    now = datetime.now(timezone.utc)
    core_features = set(
        db.execute(select(Feature.key).where(Feature.org_id == org_id, Feature.is_core.is_(True))).scalars().all()
    )

    stmt = (
        select(Customer, CustomerProfile, CustomerSegment, Subscription)
        .outerjoin(CustomerProfile, CustomerProfile.customer_id == Customer.id)
        .outerjoin(CustomerSegment, CustomerSegment.customer_id == Customer.id)
        .outerjoin(Subscription, Subscription.customer_id == Customer.id)
        .where(
            Customer.org_id == org_id,
            Customer.status != "anonymized",
            Customer.verified_churn.is_(False),
        )
    )
    if data_env and data_env != "all":
        stmt = stmt.where(Customer.data_environment == data_env)

    rows = db.execute(stmt).all()
    seen: set[str] = set()
    created = 0

    for cust, profile, seg, sub in rows:
        if cust.id in seen or not profile:
            continue
        seen.add(cust.id)
        segment_name = seg.segment_name if seg else profile.rfm_segment

        def _upsert_rec(
            rule_key: str,
            title: str,
            action: str,
            reason: str,
            priority: str,
            evidence: Dict[str, Any],
        ) -> None:
            nonlocal created
            existing = db.execute(
                select(RetentionRecommendation).where(
                    RetentionRecommendation.org_id == org_id,
                    RetentionRecommendation.customer_id == cust.id,
                    RetentionRecommendation.rule_key == rule_key,
                    RetentionRecommendation.status.in_(["Pending", "Approved"]),
                )
            ).scalar_one_or_none()
            if existing:
                return
            db.add(
                RetentionRecommendation(
                    org_id=org_id,
                    customer_id=cust.id,
                    rule_key=rule_key,
                    title=title,
                    recommended_action=action,
                    reason=reason,
                    evidence_json=evidence,
                    customer_segment=segment_name or "Unsegmented",
                    priority=priority,
                    status="Pending",
                    requires_human_approval=True,
                    data_environment=cust.data_environment,
                )
            )
            created += 1

        # Rule 1: Repeated payment failures
        if profile.payment_failure_count >= 1:
            prio = "Critical" if profile.payment_failure_count >= 2 or profile.mrr_amount >= 100 else "High"
            _upsert_rec(
                "repeated_payment_failures",
                "Investigate repeated payment failures",
                "Review failed invoice logs and reach out with billing support options (manual approval required).",
                f"Customer has {profile.payment_failure_count} recorded failed payment attempt(s) on plan '{profile.current_plan}'.",
                prio,
                {"payment_failure_count": profile.payment_failure_count, "mrr": profile.mrr_amount},
            )

        # Rule 2: Activity decline compared with previous 14-day period
        d14 = now - timedelta(days=14)
        d28 = now - timedelta(days=28)
        ev_ts = db.execute(
            select(CustomerEvent.event_timestamp).where(
                CustomerEvent.org_id == org_id,
                CustomerEvent.customer_id == cust.id,
                CustomerEvent.event_timestamp >= d28,
            )
        ).scalars().all()
        recent_14 = sum(1 for ts in ev_ts if _utc(ts) >= d14)
        prior_14 = sum(1 for ts in ev_ts if _utc(ts) < d14)
        if prior_14 >= 3 and recent_14 <= prior_14 * 0.5:
            _upsert_rec(
                "activity_decline",
                "Contact eligible customer about declining usage",
                "Assign a customer success check-in or offer a personalized product walkthrough.",
                f"Activity dropped from {prior_14} events in prior 14d to {recent_14} events in the last 14d.",
                "High" if profile.mrr_amount >= 100 else "Medium",
                {"recent_14d_events": recent_14, "prior_14d_events": prior_14, "mrr": profile.mrr_amount},
            )

        # Rule 3: Missing core feature adoption
        if core_features and profile.total_events >= 2:
            used_keys = set(
                db.execute(
                    select(FeatureUsage.feature_key).where(
                        FeatureUsage.org_id == org_id, FeatureUsage.customer_id == cust.id
                    )
                ).scalars().all()
            )
            missing_core = sorted(core_features - used_keys)
            if len(missing_core) >= 2:
                _upsert_rec(
                    "missing_core_features",
                    "Recommend relevant core product features",
                    f"Share guided documentation for unadopted core features: {', '.join(missing_core[:3])}.",
                    f"Customer has used {len(core_features - set(missing_core))}/{len(core_features)} core features.",
                    "Medium",
                    {"missing_features": missing_core, "used_features": sorted(used_keys)},
                )

        # Rule 4: Has not returned after signing up
        last_seen = _utc(cust.last_seen_at)
        first_seen = _utc(cust.first_seen_at)
        if first_seen and last_seen:
            hours_return = (last_seen - first_seen).total_seconds() / 3600.0
            days_inactive = (now - last_seen).total_seconds() / 86400.0
            if profile.total_sessions <= 1 and hours_return < 24 and days_inactive >= 3:
                _upsert_rec(
                    "onboarding_no_return",
                    "Review onboarding experience",
                    "Inspect signup drop-off session and consider sending an onboarding guide after review.",
                    f"Customer has only {profile.total_sessions} session and has not returned in {round(days_inactive, 1)} days.",
                    "Medium",
                    {"total_sessions": profile.total_sessions, "days_since_last_activity": round(days_inactive, 1)},
                )

        # Rule 5: Approaching subscription renewal
        if sub and sub.status in ("active", "trialing") and sub.current_period_end:
            days_to_renewal = (_utc(sub.current_period_end) - now).total_seconds() / 86400.0
            if 0 <= days_to_renewal <= 14:
                _upsert_rec(
                    "upcoming_renewal",
                    "Prepare upcoming subscription renewal review",
                    "Verify account health and value realization before the renewal date.",
                    f"Subscription '{sub.plan_name}' renews in {max(1, int(days_to_renewal))} day(s) (MRR: ${sub.mrr_amount:.2f}).",
                    "High" if profile.mrr_amount >= 100 or sub.cancel_at_period_end else "Low",
                    {"days_to_renewal": round(days_to_renewal, 1), "cancel_at_period_end": sub.cancel_at_period_end},
                )

    db.commit()
    return {"recommendations_created": created}
