"""Customer intelligence metrics engine with documented formulas and denominators."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    ChurnPrediction,
    Customer,
    CustomerEvent,
    CustomerProfile,
    CustomerSegment,
    Feature,
    FeatureUsage,
    Subscription,
)


def _utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _filter_customers(
    db: Session,
    org_id: str,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    plan: Optional[str] = None,
    segment: Optional[str] = None,
    source: Optional[str] = None,
    country: Optional[str] = None,
    status: Optional[str] = None,
    data_env: Optional[str] = None,
) -> List[tuple[Customer, Optional[CustomerProfile], Optional[CustomerSegment]]]:
    stmt = (
        select(Customer, CustomerProfile, CustomerSegment)
        .outerjoin(CustomerProfile, CustomerProfile.customer_id == Customer.id)
        .outerjoin(CustomerSegment, CustomerSegment.customer_id == Customer.id)
        .where(Customer.org_id == org_id, Customer.status != "anonymized")
    )
    if data_env and data_env != "all":
        stmt = stmt.where(Customer.data_environment == data_env)
    if source and source != "all":
        stmt = stmt.where(Customer.acquisition_source == source)
    if country and country != "all":
        stmt = stmt.where(Customer.country == country)
    if status and status != "all":
        stmt = stmt.where(Customer.status == status)
    if plan and plan != "all":
        stmt = stmt.where(CustomerProfile.current_plan == plan)
    if segment and segment != "all":
        stmt = stmt.where(CustomerSegment.segment_name == segment)

    rows = db.execute(stmt).all()
    if date_from or date_to:
        df = _utc(date_from)
        dt = _utc(date_to)
        filtered = []
        for c, p, s in rows:
            fs = _utc(c.first_seen_at)
            if df and fs and fs < df:
                continue
            if dt and fs and fs > dt:
                continue
            filtered.append((c, p, s))
        return filtered
    return rows


def compute_customer_metrics(
    db: Session,
    org_id: str,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    plan: Optional[str] = None,
    segment: Optional[str] = None,
    source: Optional[str] = None,
    country: Optional[str] = None,
    status: Optional[str] = None,
    data_env: Optional[str] = None,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    active_cutoff = now - timedelta(days=30)
    new_cutoff = now - timedelta(days=30)

    rows = _filter_customers(db, org_id, date_from, date_to, plan, segment, source, country, status, data_env)
    total = len(rows)
    cust_ids = [c.id for c, _, _ in rows]

    active_count = 0
    new_count = 0
    returning_count = 0
    churned_count = 0
    total_sessions = 0
    recency_values: List[float] = []
    mrr_total = 0.0
    paying_count = 0

    for c, p, _ in rows:
        last_seen = _utc(c.last_seen_at)
        first_seen = _utc(c.first_seen_at)
        is_churned = bool(c.verified_churn or c.status == "churned")
        if is_churned:
            churned_count += 1
        elif last_seen and last_seen >= active_cutoff:
            active_count += 1

        if first_seen and first_seen >= new_cutoff:
            new_count += 1
        elif p and p.total_sessions >= 2 and not is_churned:
            returning_count += 1

        if p:
            total_sessions += p.total_sessions
            if last_seen:
                recency_values.append(max(0.0, (now - last_seen).total_seconds() / 86400.0))
            if not is_churned and p.mrr_amount > 0:
                mrr_total += p.mrr_amount
                paying_count += 1

    retention_rate = ((total - churned_count) / total * 100.0) if total > 0 else 0.0
    churn_rate = (churned_count / total * 100.0) if total > 0 else 0.0
    arpc = (mrr_total / paying_count) if paying_count > 0 else 0.0
    # CLV assumption: ARPC / monthly churn rate (capped at 60 months when churn rate is near 0)
    monthly_churn_ratio = (churned_count / total) if total > 0 else 0.0
    gross_margin = 0.80
    if monthly_churn_ratio > 0:
        assumed_lifespan_months = min(60.0, 1.0 / monthly_churn_ratio)
    else:
        assumed_lifespan_months = 24.0
    clv = arpc * gross_margin * assumed_lifespan_months if paying_count > 0 else 0.0

    avg_sessions = (total_sessions / total) if total > 0 else 0.0
    avg_days_since_active = (sum(recency_values) / len(recency_values)) if recency_values else 0.0

    # Feature adoption rate: customers using >= 1 core feature / total customers
    core_features = db.execute(
        select(Feature.key).where(Feature.org_id == org_id, Feature.is_core.is_(True))
    ).scalars().all()
    adopted_customers = 0
    if cust_ids:
        fu_rows = db.execute(
            select(FeatureUsage.customer_id, FeatureUsage.feature_key).where(
                FeatureUsage.org_id == org_id, FeatureUsage.customer_id.in_(cust_ids)
            )
        ).all()
        if core_features:
            core_set = set(core_features)
            adopted_customers = len({cid for cid, fk in fu_rows if fk in core_set})
        else:
            adopted_customers = len({cid for cid, _ in fu_rows})
    feature_adoption_rate = (adopted_customers / total * 100.0) if total > 0 else 0.0

    # Subscription renewal rate from subscriptions table
    sub_stmt = select(Subscription).where(Subscription.org_id == org_id)
    if data_env and data_env != "all":
        sub_stmt = sub_stmt.where(Subscription.data_environment == data_env)
    subs = db.execute(sub_stmt).scalars().all()
    if cust_ids:
        cust_id_set = set(cust_ids)
        subs = [s for s in subs if s.customer_id in cust_id_set]
    total_subs = len(subs)
    active_or_trial = sum(1 for s in subs if s.status in ("active", "trialing"))
    canceled_subs = sum(1 for s in subs if s.status == "canceled")
    renewal_rate = ((active_or_trial / total_subs) * 100.0) if total_subs > 0 else 0.0

    # High-risk churn prediction count (model estimate only!)
    at_risk_pred_count = 0
    if cust_ids:
        preds = db.execute(
            select(ChurnPrediction)
            .where(ChurnPrediction.org_id == org_id, ChurnPrediction.customer_id.in_(cust_ids))
            .order_by(ChurnPrediction.predicted_at.desc())
        ).scalars().all()
        latest_by_cust: Dict[str, ChurnPrediction] = {}
        for pr in preds:
            latest_by_cust.setdefault(pr.customer_id, pr)
        at_risk_pred_count = sum(1 for pr in latest_by_cust.values() if pr.risk_category == "High")

    # Recent growth trend (monthly signups vs churned)
    growth_buckets: Dict[str, Dict[str, Any]] = {}
    for c, p, _ in rows:
        fs = _utc(c.first_seen_at)
        if not fs:
            continue
        key = fs.strftime("%Y-%m")
        entry = growth_buckets.setdefault(key, {"month": key, "new_customers": 0, "churned": 0, "active": 0, "mrr": 0.0})
        entry["new_customers"] += 1
        if c.verified_churn or c.status == "churned":
            entry["churned"] += 1
        else:
            entry["active"] += 1
            entry["mrr"] = round(entry["mrr"] + (p.mrr_amount if p else 0.0), 2)
    trend = []
    running_total = 0
    running_churn = 0
    for k in sorted(growth_buckets.keys()):
        b = growth_buckets[k]
        running_total += b["new_customers"]
        running_churn += b["churned"]
        ret = ((running_total - running_churn) / running_total * 100.0) if running_total > 0 else 100.0
        ch = (running_churn / running_total * 100.0) if running_total > 0 else 0.0
        trend.append(
            {
                "month": k,
                "new_customers": b["new_customers"],
                "total_customers": running_total,
                "churned": b["churned"],
                "retention_rate": round(ret, 1),
                "churn_rate": round(ch, 1),
                "mrr": b["mrr"],
            }
        )

    # Filter options
    all_custs = db.execute(
        select(Customer, CustomerProfile, CustomerSegment)
        .outerjoin(CustomerProfile, CustomerProfile.customer_id == Customer.id)
        .outerjoin(CustomerSegment, CustomerSegment.customer_id == Customer.id)
        .where(Customer.org_id == org_id, Customer.status != "anonymized")
    ).all()
    available_filters = {
        "plans": sorted({p.current_plan for _, p, _ in all_custs if p and p.current_plan}),
        "segments": sorted({s.segment_name for _, _, s in all_custs if s and s.segment_name}),
        "sources": sorted({c.acquisition_source for c, _, _ in all_custs if c.acquisition_source}),
        "countries": sorted({c.country for c, _, _ in all_custs if c.country}),
        "statuses": sorted({c.status for c, _, _ in all_custs if c.status}),
        "environments": sorted({c.data_environment for c, _, _ in all_custs if c.data_environment}),
    }

    latest_events_stmt = (
        select(CustomerEvent)
        .where(CustomerEvent.org_id == org_id)
        .order_by(CustomerEvent.received_timestamp.desc())
        .limit(8)
    )
    if data_env and data_env != "all":
        latest_events_stmt = latest_events_stmt.where(CustomerEvent.data_environment == data_env)
    latest_events = [
        {
            "id": e.id,
            "event_id": e.event_id,
            "distinct_id": e.distinct_id,
            "event_name": e.event_name,
            "page_or_feature": e.page_or_feature,
            "source": e.source,
            "event_timestamp": e.event_timestamp.isoformat(),
            "processing_status": e.processing_status,
            "data_environment": e.data_environment,
        }
        for e in db.execute(latest_events_stmt).scalars().all()
    ]

    return {
        "has_billing_data": total_subs > 0 or mrr_total > 0,
        "summary": {
            "total_customers": total,
            "active_customers": active_count,
            "inactive_customers": max(0, total - active_count - churned_count),
            "new_customers": new_count,
            "returning_customers": returning_count,
            "churned_customers": churned_count,
            "at_risk_customers": at_risk_pred_count,
            "retention_rate": round(retention_rate, 2),
            "churn_rate": round(churn_rate, 2),
            "mrr": round(mrr_total, 2),
            "arpc": round(arpc, 2),
            "clv": round(clv, 2),
            "avg_sessions_per_customer": round(avg_sessions, 2),
            "avg_days_since_last_activity": round(avg_days_since_active, 2),
            "feature_adoption_rate": round(feature_adoption_rate, 2),
            "subscription_renewal_rate": round(renewal_rate, 2),
            "active_subscriptions": active_or_trial,
            "canceled_subscriptions": canceled_subs,
        },
        "formulas": {
            "retention_rate": "(Total customers − Verified churned customers) / Total customers × 100",
            "churn_rate": "Verified churned customers / Total customers × 100",
            "mrr": "Sum of normalized monthly recurring amount across active (non-churned) paying customers",
            "arpc": "MRR / Number of active paying customers (MRR > 0)",
            "clv": "ARPC × 80% assumed gross margin × min(60, 1 / churn_ratio) months (24 months fallback if churn = 0%)",
            "feature_adoption_rate": "Customers who used ≥1 core feature / Total customers × 100",
            "subscription_renewal_rate": "(Active + trialing subscriptions) / Total recorded subscriptions × 100",
            "avg_sessions_per_customer": "Total recorded sessions / Total customers",
            "avg_days_since_last_activity": "Mean days elapsed since last_seen_at across customers with activity",
        },
        "trend": trend,
        "available_filters": available_filters,
        "latest_events": latest_events,
    }
