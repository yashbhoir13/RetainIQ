"""Customer intelligence, retention, cohort, segmentation, product usage, and subscription analytics routes."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.cohorts import compute_retention_analytics
from app.analytics.metrics import compute_customer_metrics
from app.analytics.product_usage import compute_product_usage
from app.analytics.segmentation import get_segmentation_overview, recompute_rfm_segments
from app.core.deps import get_current_user, require_roles
from app.database.session import get_db
from app.models import (
    ChurnPrediction,
    Customer,
    CustomerEvent,
    CustomerProfile,
    CustomerSegment,
    FeatureUsage,
    Invoice,
    PaymentEvent,
    RetentionRecommendation,
    Subscription,
    SubscriptionHistory,
    User,
)

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/overview")
def overview(
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    plan: Optional[str] = Query(default=None),
    segment: Optional[str] = Query(default=None),
    source: Optional[str] = Query(default=None),
    country: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    data_env: Optional[str] = Query(default="all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_customer_metrics(
        db,
        org_id=current_user.org_id,
        date_from=date_from,
        date_to=date_to,
        plan=plan,
        segment=segment,
        source=source,
        country=country,
        status=status,
        data_env=data_env,
    )


@router.get("/customers")
def list_customers(
    search: Optional[str] = Query(default=None),
    plan: Optional[str] = Query(default=None),
    segment: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    data_env: Optional[str] = Query(default="all"),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Customer, CustomerProfile, CustomerSegment)
        .outerjoin(CustomerProfile, CustomerProfile.customer_id == Customer.id)
        .outerjoin(CustomerSegment, CustomerSegment.customer_id == Customer.id)
        .where(Customer.org_id == current_user.org_id)
        .order_by(Customer.last_seen_at.desc())
    )
    if data_env and data_env != "all":
        stmt = stmt.where(Customer.data_environment == data_env)
    if status and status != "all":
        stmt = stmt.where(Customer.status == status)
    if plan and plan != "all":
        stmt = stmt.where(CustomerProfile.current_plan == plan)
    if segment and segment != "all":
        stmt = stmt.where(CustomerSegment.segment_name == segment)

    rows = db.execute(stmt).all()

    # Latest prediction per customer
    preds = db.execute(
        select(ChurnPrediction)
        .where(ChurnPrediction.org_id == current_user.org_id)
        .order_by(ChurnPrediction.predicted_at.desc())
    ).scalars().all()
    latest_pred = {}
    for pr in preds:
        latest_pred.setdefault(pr.customer_id, pr)

    results = []
    q = (search or "").strip().lower()
    for c, p, s in rows:
        haystack = f"{c.external_id} {c.display_name or ''} {c.company_name or ''} {c.pseudonymous_id}".lower()
        if q and q not in haystack:
            continue
        pr = latest_pred.get(c.id)
        results.append(
            {
                "id": c.id,
                "external_id": c.external_id,
                "pseudonymous_id": c.pseudonymous_id,
                "display_name": c.display_name or c.pseudonymous_id,
                "company_name": c.company_name,
                "email_masked": c.email_masked,
                "status": c.status,
                "verified_churn": c.verified_churn,
                "acquisition_source": c.acquisition_source,
                "country": c.country,
                "plan": p.current_plan if p else "free",
                "mrr_amount": round(p.mrr_amount, 2) if p else 0.0,
                "lifetime_revenue": round(p.lifetime_revenue, 2) if p else 0.0,
                "total_events": p.total_events if p else 0,
                "total_sessions": p.total_sessions if p else 0,
                "days_since_last_activity": round(p.days_since_last_activity, 1) if p else 0.0,
                "segment_name": s.segment_name if s else (p.rfm_segment if p else "Unsegmented"),
                "rfm_code": s.rfm_code if s else None,
                "risk_probability": pr.churn_probability if pr else None,
                "risk_category": pr.risk_category if pr else None,
                "model_version_tag": pr.model_version_tag if pr else None,
                "data_environment": c.data_environment,
                "is_test_data": c.is_test_data,
                "first_seen_at": c.first_seen_at.isoformat() if c.first_seen_at else None,
                "last_seen_at": c.last_seen_at.isoformat() if c.last_seen_at else None,
            }
        )
        if len(results) >= limit:
            break

    return {"count": len(results), "customers": results}


@router.get("/customers/{customer_id}")
def get_customer_detail(
    customer_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cust = db.execute(
        select(Customer).where(Customer.org_id == current_user.org_id, Customer.id == customer_id)
    ).scalar_one_or_none()
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")

    profile = db.execute(select(CustomerProfile).where(CustomerProfile.customer_id == cust.id)).scalar_one_or_none()
    segment = db.execute(select(CustomerSegment).where(CustomerSegment.customer_id == cust.id)).scalar_one_or_none()
    events = db.execute(
        select(CustomerEvent)
        .where(CustomerEvent.org_id == current_user.org_id, CustomerEvent.customer_id == cust.id)
        .order_by(CustomerEvent.event_timestamp.desc())
        .limit(40)
    ).scalars().all()
    features = db.execute(
        select(FeatureUsage)
        .where(FeatureUsage.org_id == current_user.org_id, FeatureUsage.customer_id == cust.id)
        .order_by(FeatureUsage.usage_count.desc())
    ).scalars().all()
    subs = db.execute(
        select(Subscription).where(Subscription.org_id == current_user.org_id, Subscription.customer_id == cust.id)
    ).scalars().all()
    sub_history = db.execute(
        select(SubscriptionHistory)
        .where(SubscriptionHistory.org_id == current_user.org_id, SubscriptionHistory.customer_id == cust.id)
        .order_by(SubscriptionHistory.occurred_at.desc())
    ).scalars().all()
    pred = db.execute(
        select(ChurnPrediction)
        .where(ChurnPrediction.org_id == current_user.org_id, ChurnPrediction.customer_id == cust.id)
        .order_by(ChurnPrediction.predicted_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    recs = db.execute(
        select(RetentionRecommendation)
        .where(
            RetentionRecommendation.org_id == current_user.org_id,
            RetentionRecommendation.customer_id == cust.id,
        )
        .order_by(RetentionRecommendation.created_at.desc())
    ).scalars().all()

    return {
        "customer": {
            "id": cust.id,
            "external_id": cust.external_id,
            "pseudonymous_id": cust.pseudonymous_id,
            "display_name": cust.display_name,
            "company_name": cust.company_name,
            "email_masked": cust.email_masked,
            "status": cust.status,
            "verified_churn": cust.verified_churn,
            "churn_reason": cust.churn_reason,
            "acquisition_source": cust.acquisition_source,
            "country": cust.country,
            "consent_analytics": cust.consent_analytics,
            "data_environment": cust.data_environment,
            "is_test_data": cust.is_test_data,
            "first_seen_at": cust.first_seen_at.isoformat() if cust.first_seen_at else None,
            "last_seen_at": cust.last_seen_at.isoformat() if cust.last_seen_at else None,
        },
        "profile": {
            "current_plan": profile.current_plan if profile else "free",
            "mrr_amount": profile.mrr_amount if profile else 0.0,
            "lifetime_revenue": profile.lifetime_revenue if profile else 0.0,
            "total_events": profile.total_events if profile else 0,
            "total_sessions": profile.total_sessions if profile else 0,
            "total_logins": profile.total_logins if profile else 0,
            "distinct_features_used": profile.distinct_features_used if profile else 0,
            "payment_failure_count": profile.payment_failure_count if profile else 0,
            "support_ticket_count": profile.support_ticket_count if profile else 0,
            "tenure_days": profile.tenure_days if profile else 0.0,
            "days_since_last_activity": profile.days_since_last_activity if profile else 0.0,
        },
        "segment": {
            "segment_name": segment.segment_name if segment else "Unsegmented",
            "rfm_code": segment.rfm_code if segment else None,
            "r_score": segment.r_score if segment else None,
            "f_score": segment.f_score if segment else None,
            "m_score": segment.m_score if segment else None,
        },
        "prediction": {
            "churn_probability": pred.churn_probability,
            "risk_category": pred.risk_category,
            "contributing_features": pred.contributing_features,
            "data_completeness": pred.data_completeness,
            "model_version_tag": pred.model_version_tag,
            "predicted_at": pred.predicted_at.isoformat(),
            "disclaimer": pred.disclaimer,
        }
        if pred
        else None,
        "timeline": [
            {
                "event_id": e.event_id,
                "event_name": e.event_name,
                "page_or_feature": e.page_or_feature,
                "source": e.source,
                "event_timestamp": e.event_timestamp.isoformat(),
                "properties": e.properties,
            }
            for e in events
        ],
        "feature_usage": [
            {
                "feature_key": f.feature_key,
                "usage_count": f.usage_count,
                "last_used_at": f.last_used_at.isoformat(),
            }
            for f in features
        ],
        "subscriptions": [
            {
                "id": s.id,
                "external_subscription_id": s.external_subscription_id,
                "plan_name": s.plan_name,
                "status": s.status,
                "mrr_amount": s.mrr_amount,
                "billing_interval": s.billing_interval,
                "cancel_at_period_end": s.cancel_at_period_end,
                "is_test_data": s.is_test_data,
                "current_period_end": s.current_period_end.isoformat() if s.current_period_end else None,
            }
            for s in subs
        ],
        "subscription_history": [
            {
                "change_type": h.change_type,
                "previous_plan": h.previous_plan,
                "new_plan": h.new_plan,
                "mrr_delta": h.mrr_delta,
                "occurred_at": h.occurred_at.isoformat(),
                "is_test_data": h.is_test_data,
            }
            for h in sub_history
        ],
        "recommendations": [
            {
                "id": r.id,
                "title": r.title,
                "priority": r.priority,
                "status": r.status,
                "reason": r.reason,
            }
            for r in recs
        ],
    }


@router.get("/retention")
def retention(
    data_env: Optional[str] = Query(default="all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_retention_analytics(db, current_user.org_id, data_env)


@router.get("/segmentation")
def segmentation(
    data_env: Optional[str] = Query(default="all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_segmentation_overview(db, current_user.org_id, data_env)


@router.post("/segmentation/recompute")
def recompute_segmentation(
    data_env: Optional[str] = Query(default="all"),
    current_user: User = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    return recompute_rfm_segments(db, current_user.org_id, data_env)


@router.get("/product-usage")
def product_usage(
    data_env: Optional[str] = Query(default="all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_product_usage(db, current_user.org_id, data_env)


@router.get("/subscriptions")
def subscriptions_analytics(
    data_env: Optional[str] = Query(default="all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    s_stmt = select(Subscription).where(Subscription.org_id == current_user.org_id)
    i_stmt = select(Invoice).where(Invoice.org_id == current_user.org_id)
    p_stmt = select(PaymentEvent).where(PaymentEvent.org_id == current_user.org_id)
    h_stmt = select(SubscriptionHistory).where(SubscriptionHistory.org_id == current_user.org_id).order_by(SubscriptionHistory.occurred_at.desc())

    if data_env and data_env != "all":
        s_stmt = s_stmt.where(Subscription.data_environment == data_env)
        i_stmt = i_stmt.where(Invoice.data_environment == data_env)

    subs = db.execute(s_stmt).scalars().all()
    invoices = db.execute(i_stmt).scalars().all()
    payments = db.execute(p_stmt).scalars().all()
    history = db.execute(h_stmt).scalars().all()

    sub_ids = {s.id for s in subs}
    history = [h for h in history if h.subscription_id in sub_ids]

    active_subs = [s for s in subs if s.status in ("active", "trialing")]
    canceled_subs = [s for s in subs if s.status == "canceled"]
    past_due_subs = [s for s in subs if s.status in ("past_due", "unpaid")]
    failed_payments = [p for p in payments if p.event_type == "payment_failed"]
    upgrades = [h for h in history if h.change_type == "upgraded"]
    downgrades = [h for h in history if h.change_type == "downgraded"]

    total_mrr = round(sum(s.mrr_amount for s in active_subs), 2)

    # Plan breakdown
    plan_map = defaultdict(lambda: {"plan": "", "active": 0, "canceled": 0, "past_due": 0, "mrr": 0.0})
    for s in subs:
        pm = plan_map[s.plan_name]
        pm["plan"] = s.plan_name
        if s.status in ("active", "trialing"):
            pm["active"] += 1
            pm["mrr"] = round(pm["mrr"] + s.mrr_amount, 2)
        elif s.status == "canceled":
            pm["canceled"] += 1
        elif s.status in ("past_due", "unpaid"):
            pm["past_due"] += 1

    # Monthly MRR movement
    mrr_monthly = defaultdict(lambda: {"month": "", "new_mrr": 0.0, "expansion_mrr": 0.0, "contraction_mrr": 0.0, "churned_mrr": 0.0})
    for h in history:
        mk = h.occurred_at.strftime("%Y-%m")
        mm = mrr_monthly[mk]
        mm["month"] = mk
        if h.change_type == "created":
            mm["new_mrr"] = round(mm["new_mrr"] + max(0.0, h.mrr_delta), 2)
        elif h.change_type == "upgraded":
            mm["expansion_mrr"] = round(mm["expansion_mrr"] + max(0.0, h.mrr_delta), 2)
        elif h.change_type == "downgraded":
            mm["contraction_mrr"] = round(mm["contraction_mrr"] + abs(h.mrr_delta), 2)
        elif h.change_type == "canceled":
            mm["churned_mrr"] = round(mm["churned_mrr"] + abs(h.mrr_delta), 2)

    return {
        "has_billing_data": len(subs) > 0,
        "summary": {
            "active_subscriptions": len(active_subs),
            "new_subscriptions": sum(1 for h in history if h.change_type == "created"),
            "cancellations": len(canceled_subs),
            "payment_issues_past_due": len(past_due_subs),
            "failed_payments": len(failed_payments),
            "upgrades": len(upgrades),
            "downgrades": len(downgrades),
            "mrr": total_mrr,
            "test_mode_records": sum(1 for s in subs if s.is_test_data),
        },
        "by_plan": list(plan_map.values()),
        "mrr_trend": [mrr_monthly[k] for k in sorted(mrr_monthly.keys())],
        "recent_history": [
            {
                "id": h.id,
                "change_type": h.change_type,
                "previous_plan": h.previous_plan,
                "new_plan": h.new_plan,
                "mrr_delta": h.mrr_delta,
                "occurred_at": h.occurred_at.isoformat(),
                "is_test_data": h.is_test_data,
            }
            for h in history[:25]
        ],
        "recent_invoices": [
            {
                "id": inv.id,
                "external_invoice_id": inv.external_invoice_id,
                "amount_due": round(inv.amount_due_cents / 100.0, 2),
                "amount_paid": round(inv.amount_paid_cents / 100.0, 2),
                "currency": inv.currency,
                "status": inv.status,
                "attempt_count": inv.attempt_count,
                "issued_at": inv.issued_at.isoformat(),
                "is_test_data": inv.is_test_data,
            }
            for inv in sorted(invoices, key=lambda x: x.issued_at, reverse=True)[:20]
        ],
    }
