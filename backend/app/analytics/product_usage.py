"""Product usage analytics: feature adoption, user journeys, funnels, and drop-off analysis."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Customer, CustomerEvent, Feature, FeatureUsage


def compute_product_usage(
    db: Session,
    org_id: str,
    data_env: Optional[str] = None,
) -> Dict[str, Any]:
    c_stmt = select(Customer.id).where(Customer.org_id == org_id, Customer.status != "anonymized")
    fu_stmt = select(FeatureUsage).where(FeatureUsage.org_id == org_id)
    ev_stmt = select(CustomerEvent).where(CustomerEvent.org_id == org_id).order_by(CustomerEvent.event_timestamp.asc())

    if data_env and data_env != "all":
        c_stmt = c_stmt.where(Customer.data_environment == data_env)
        fu_stmt = fu_stmt.where(FeatureUsage.data_environment == data_env)
        ev_stmt = ev_stmt.where(CustomerEvent.data_environment == data_env)

    total_customers = len(db.execute(c_stmt).scalars().all())
    features_meta = {
        f.key: f for f in db.execute(select(Feature).where(Feature.org_id == org_id)).scalars().all()
    }
    fu_rows = db.execute(fu_stmt).scalars().all()

    agg: Dict[str, Dict[str, Any]] = {}
    for fk, f in features_meta.items():
        agg[fk] = {
            "feature_key": fk,
            "feature_name": f.name,
            "category": f.category,
            "is_core": f.is_core,
            "total_uses": 0,
            "unique_users": set(),
        }

    for fu in fu_rows:
        item = agg.setdefault(
            fu.feature_key,
            {
                "feature_key": fu.feature_key,
                "feature_name": fu.feature_key.replace("_", " ").title(),
                "category": "general",
                "is_core": False,
                "total_uses": 0,
                "unique_users": set(),
            },
        )
        item["total_uses"] += fu.usage_count
        item["unique_users"].add(fu.customer_id)

    feature_list = []
    for item in agg.values():
        uniq = len(item["unique_users"])
        adoption = (uniq / total_customers * 100.0) if total_customers > 0 else 0.0
        feature_list.append(
            {
                "feature_key": item["feature_key"],
                "feature_name": item["feature_name"],
                "category": item["category"],
                "is_core": item["is_core"],
                "total_uses": item["total_uses"],
                "unique_customers": uniq,
                "adoption_rate": round(adoption, 1),
            }
        )

    feature_list.sort(key=lambda x: x["total_uses"], reverse=True)
    most_used = feature_list[:5]
    least_used = sorted(feature_list, key=lambda x: (x["total_uses"], x["unique_customers"]))[:5]

    # Conversion funnel
    events = db.execute(ev_stmt).scalars().all()
    step_sets: Dict[str, set[str]] = {
        "Signed Up / Identified": set(),
        "Logged In": set(),
        "Viewed Page": set(),
        "Used Feature": set(),
        "Viewed Billing / Upgraded": set(),
    }
    session_events: Dict[str, List[str]] = defaultdict(list)

    for ev in events:
        actor = ev.distinct_id
        name = ev.event_name
        if name in ("user_signed_up", "user_logged_in", "page_viewed", "feature_used"):
            step_sets["Signed Up / Identified"].add(actor)
        if name == "user_logged_in":
            step_sets["Logged In"].add(actor)
        if name in ("page_viewed", "feature_used"):
            step_sets["Viewed Page"].add(actor)
        if name == "feature_used":
            step_sets["Used Feature"].add(actor)
        if name in ("subscription_viewed", "subscription_upgraded"):
            step_sets["Viewed Billing / Upgraded"].add(actor)
        if ev.session_id:
            session_events[ev.session_id].append(ev.page_or_feature or name)

    funnel = []
    prev_count = None
    top_count = max(1, len(step_sets["Signed Up / Identified"]))
    for step_name, users in step_sets.items():
        cnt = len(users)
        conv_from_prev = round(cnt / prev_count * 100.0, 1) if prev_count and prev_count > 0 else 100.0
        drop_off = round(max(0.0, 100.0 - conv_from_prev), 1) if prev_count is not None else 0.0
        funnel.append(
            {
                "step": step_name,
                "users": cnt,
                "conversion_from_top_pct": round(cnt / top_count * 100.0, 1),
                "step_conversion_pct": conv_from_prev,
                "drop_off_pct": drop_off,
            }
        )
        prev_count = cnt

    # Common user journey transitions (A -> B)
    transitions: Counter[tuple[str, str]] = Counter()
    for seq in session_events.values():
        for a, b in zip(seq, seq[1:]):
            if a != b:
                transitions[(a, b)] += 1
    journeys = [
        {"from": a, "to": b, "count": cnt}
        for (a, b), cnt in transitions.most_common(10)
    ]

    return {
        "total_customers": total_customers,
        "features": feature_list,
        "most_used": most_used,
        "least_used": least_used,
        "funnel": funnel,
        "journeys": journeys,
    }
