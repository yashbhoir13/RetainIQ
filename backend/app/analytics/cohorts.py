"""Retention curves, cohort retention matrix, lifecycle breakdown, and segment retention."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Customer, CustomerEvent, CustomerProfile


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def compute_retention_analytics(
    db: Session,
    org_id: str,
    data_env: Optional[str] = None,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    c_stmt = (
        select(Customer, CustomerProfile)
        .outerjoin(CustomerProfile, CustomerProfile.customer_id == Customer.id)
        .where(Customer.org_id == org_id, Customer.status != "anonymized")
    )
    e_stmt = select(CustomerEvent.customer_id, CustomerEvent.event_timestamp).where(
        CustomerEvent.org_id == org_id, CustomerEvent.customer_id.is_not(None)
    )
    if data_env and data_env != "all":
        c_stmt = c_stmt.where(Customer.data_environment == data_env)
        e_stmt = e_stmt.where(CustomerEvent.data_environment == data_env)

    cust_rows = db.execute(c_stmt).all()
    events = db.execute(e_stmt).all()

    events_by_cust: Dict[str, List[datetime]] = defaultdict(list)
    for cid, ts in events:
        if cid and ts:
            events_by_cust[cid].append(_utc(ts))

    # Daily (D1..D14), Weekly (W1..W8), Monthly (M0..M5) retention
    daily_retention = _window_retention(cust_rows, events_by_cust, now, unit_days=1, periods=[1, 3, 7, 14, 30], prefix="D")
    weekly_retention = _window_retention(cust_rows, events_by_cust, now, unit_days=7, periods=[1, 2, 3, 4, 6, 8], prefix="W")
    monthly_retention = _window_retention(cust_rows, events_by_cust, now, unit_days=30, periods=[0, 1, 2, 3, 4, 5], prefix="M")

    # Cohort retention matrix by signup month
    cohorts_raw: Dict[str, List[Customer]] = defaultdict(list)
    for c, _ in cust_rows:
        month_key = _utc(c.first_seen_at).strftime("%Y-%m")
        cohorts_raw[month_key].append(c)

    cohort_matrix: List[Dict[str, Any]] = []
    for cohort_month in sorted(cohorts_raw.keys())[-8:]:
        members = cohorts_raw[cohort_month]
        size = len(members)
        periods: List[Optional[float]] = []
        for m_offset in range(6):
            retained = 0
            eligible = 0
            for c in members:
                fs = _utc(c.first_seen_at)
                period_start = fs + timedelta(days=30 * m_offset)
                if period_start > now:
                    continue
                eligible += 1
                period_end = fs + timedelta(days=30 * (m_offset + 1))
                cust_ts = events_by_cust.get(c.id, [])
                if m_offset == 0 or any(period_start <= t <= period_end for t in cust_ts):
                    retained += 1
            if eligible == 0:
                periods.append(None)
            else:
                periods.append(round((retained / eligible) * 100.0, 1))
        cohort_matrix.append(
            {
                "cohort": cohort_month,
                "size": size,
                "periods": periods,
            }
        )

    # Lifecycle breakdown
    lifecycle_counts: Dict[str, int] = defaultdict(int)
    for c, _ in cust_rows:
        lifecycle_counts[c.status] += 1
    lifecycle = [{"stage": k, "count": v} for k, v in sorted(lifecycle_counts.items(), key=lambda x: -x[1])]

    # Retention by subscription plan
    plan_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"total": 0, "churned": 0})
    source_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"total": 0, "churned": 0})
    for c, p in cust_rows:
        plan_name = p.current_plan if p else "free"
        src = c.acquisition_source or "unknown"
        plan_stats[plan_name]["total"] += 1
        source_stats[src]["total"] += 1
        if c.verified_churn or c.status == "churned":
            plan_stats[plan_name]["churned"] += 1
            source_stats[src]["churned"] += 1

    by_plan = [
        {
            "plan": k,
            "total": v["total"],
            "retained": v["total"] - v["churned"],
            "churned": v["churned"],
            "retention_rate": round((v["total"] - v["churned"]) / v["total"] * 100.0, 1) if v["total"] else 0.0,
        }
        for k, v in sorted(plan_stats.items())
    ]
    by_source = [
        {
            "source": k,
            "total": v["total"],
            "retained": v["total"] - v["churned"],
            "churned": v["churned"],
            "retention_rate": round((v["total"] - v["churned"]) / v["total"] * 100.0, 1) if v["total"] else 0.0,
        }
        for k, v in sorted(source_stats.items())
    ]

    return {
        "daily_retention": daily_retention,
        "weekly_retention": weekly_retention,
        "monthly_retention": monthly_retention,
        "cohort_matrix": cohort_matrix,
        "lifecycle": lifecycle,
        "by_plan": by_plan,
        "by_source": by_source,
        "total_customers_analyzed": len(cust_rows),
    }


def _window_retention(
    cust_rows: List[tuple[Customer, Optional[CustomerProfile]]],
    events_by_cust: Dict[str, List[datetime]],
    now: datetime,
    unit_days: int,
    periods: List[int],
    prefix: str,
) -> List[Dict[str, Any]]:
    results = []
    for p in periods:
        eligible = 0
        retained = 0
        for c, _ in cust_rows:
            fs = _utc(c.first_seen_at)
            if p == 0:
                eligible += 1
                retained += 1
                continue
            target_start = fs + timedelta(days=p * unit_days)
            if target_start > now:
                continue
            eligible += 1
            # Active on or after target start window
            if any(t >= target_start for t in events_by_cust.get(c.id, [])):
                retained += 1
        rate = (retained / eligible * 100.0) if eligible > 0 else 0.0
        results.append(
            {
                "period": f"{prefix}{p}",
                "eligible_customers": eligible,
                "retained_customers": retained,
                "retention_rate": round(rate, 1),
            }
        )
    return results
