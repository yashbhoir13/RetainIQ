"""RFM (Recency, Frequency, Monetary) customer segmentation engine."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Customer, CustomerProfile, CustomerSegment


def _score_series(values: List[float], higher_is_better: bool = True) -> List[int]:
    if not values:
        return []
    arr = np.array(values, dtype=float)
    if np.all(arr == arr[0]):
        return [3 for _ in values]
    q20, q40, q60, q80 = np.quantile(arr, [0.2, 0.4, 0.6, 0.8])
    scores = []
    for v in arr:
        if v <= q20:
            s = 1
        elif v <= q40:
            s = 2
        elif v <= q60:
            s = 3
        elif v <= q80:
            s = 4
        else:
            s = 5
        scores.append(s if higher_is_better else (6 - s))
    return scores


def _assign_segment_name(
    r: int,
    f: int,
    m: int,
    tenure_days: float,
    recency_days: float,
    verified_churn: bool,
    cust_status: str,
) -> str:
    # Explicitly respect verified churn; DO NOT classify inactivity alone as churned/lost!
    if verified_churn or cust_status == "churned":
        return "Lost customers"
    if tenure_days <= 21 and recency_days <= 14:
        return "New customers"
    if r >= 4 and f >= 4 and m >= 4:
        return "High-value active customers"
    if r >= 3 and f >= 3 and m >= 2:
        return "Loyal customers"
    if m >= 4 and r <= 2:
        return "At-risk high-value customers"
    if recency_days > 30:
        return "Inactive customers"
    if r <= 2 or (r == 3 and f <= 2):
        return "Potential churn customers"
    return "Loyal customers"


def recompute_rfm_segments(db: Session, org_id: str, data_env: Optional[str] = None) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    stmt = (
        select(Customer, CustomerProfile)
        .outerjoin(CustomerProfile, CustomerProfile.customer_id == Customer.id)
        .where(Customer.org_id == org_id, Customer.status != "anonymized")
    )
    if data_env and data_env != "all":
        stmt = stmt.where(Customer.data_environment == data_env)

    rows = db.execute(stmt).all()
    if not rows:
        return {"customers_segmented": 0, "segments": []}

    recencies: List[float] = []
    frequencies: List[float] = []
    monetaries: List[float] = []
    tenures: List[float] = []

    for c, p in rows:
        ls = c.last_seen_at
        if ls and ls.tzinfo is None:
            ls = ls.replace(tzinfo=timezone.utc)
        fs = c.first_seen_at
        if fs and fs.tzinfo is None:
            fs = fs.replace(tzinfo=timezone.utc)
        rec = max(0.0, (now - ls).total_seconds() / 86400.0) if ls else 99.0
        ten = max(0.0, (now - fs).total_seconds() / 86400.0) if fs else 0.0
        freq = float(p.total_events if p else 0)
        mon = float(p.lifetime_revenue if p else 0.0)
        recencies.append(round(rec, 2))
        frequencies.append(freq)
        monetaries.append(round(mon, 2))
        tenures.append(round(ten, 2))

    r_scores = _score_series(recencies, higher_is_better=False)
    f_scores = _score_series(frequencies, higher_is_better=True)
    m_scores = _score_series(monetaries, higher_is_better=True)

    counts: Dict[str, int] = {}
    for idx, (c, p) in enumerate(rows):
        rs, fs_s, ms = r_scores[idx], f_scores[idx], m_scores[idx]
        rfm_code = f"{rs}{fs_s}{ms}"
        seg_name = _assign_segment_name(
            rs,
            fs_s,
            ms,
            tenures[idx],
            recencies[idx],
            bool(c.verified_churn),
            c.status,
        )
        counts[seg_name] = counts.get(seg_name, 0) + 1

        seg_row = db.execute(
            select(CustomerSegment).where(
                CustomerSegment.org_id == org_id, CustomerSegment.customer_id == c.id
            )
        ).scalar_one_or_none()
        if not seg_row:
            seg_row = CustomerSegment(
                org_id=org_id,
                customer_id=c.id,
                segment_name=seg_name,
                recency_days=recencies[idx],
                frequency_count=int(frequencies[idx]),
                monetary_value=monetaries[idx],
                r_score=rs,
                f_score=fs_s,
                m_score=ms,
                rfm_code=rfm_code,
                computed_at=now,
                data_environment=c.data_environment,
            )
            db.add(seg_row)
        else:
            seg_row.segment_name = seg_name
            seg_row.recency_days = recencies[idx]
            seg_row.frequency_count = int(frequencies[idx])
            seg_row.monetary_value = monetaries[idx]
            seg_row.r_score = rs
            seg_row.f_score = fs_s
            seg_row.m_score = ms
            seg_row.rfm_code = rfm_code
            seg_row.computed_at = now
            seg_row.data_environment = c.data_environment

        if p:
            p.rfm_segment = seg_name
            p.rfm_score = rfm_code
            p.days_since_last_activity = recencies[idx]
            p.tenure_days = tenures[idx]

    db.commit()
    return {"customers_segmented": len(rows), "segments": counts}


def get_segmentation_overview(db: Session, org_id: str, data_env: Optional[str] = None) -> Dict[str, Any]:
    stmt = (
        select(CustomerSegment, Customer, CustomerProfile)
        .join(Customer, Customer.id == CustomerSegment.customer_id)
        .outerjoin(CustomerProfile, CustomerProfile.customer_id == Customer.id)
        .where(CustomerSegment.org_id == org_id, Customer.status != "anonymized")
    )
    if data_env and data_env != "all":
        stmt = stmt.where(Customer.data_environment == data_env)

    rows = db.execute(stmt).all()
    if not rows:
        # Attempt automatic initial compute if customers exist
        recompute_rfm_segments(db, org_id, data_env)
        rows = db.execute(stmt).all()

    summary_map: Dict[str, Dict[str, Any]] = {}
    records: List[Dict[str, Any]] = []
    for seg, c, p in rows:
        entry = summary_map.setdefault(
            seg.segment_name,
            {
                "segment_name": seg.segment_name,
                "customer_count": 0,
                "total_revenue": 0.0,
                "total_mrr": 0.0,
                "recency_sum": 0.0,
                "frequency_sum": 0.0,
            },
        )
        entry["customer_count"] += 1
        entry["total_revenue"] += seg.monetary_value
        entry["total_mrr"] += (p.mrr_amount if p and not c.verified_churn else 0.0)
        entry["recency_sum"] += seg.recency_days
        entry["frequency_sum"] += seg.frequency_count
        records.append(
            {
                "customer_id": c.id,
                "external_id": c.external_id,
                "display_name": c.display_name or c.pseudonymous_id,
                "status": c.status,
                "verified_churn": c.verified_churn,
                "plan": p.current_plan if p else "free",
                "segment_name": seg.segment_name,
                "rfm_code": seg.rfm_code,
                "r_score": seg.r_score,
                "f_score": seg.f_score,
                "m_score": seg.m_score,
                "recency_days": round(seg.recency_days, 1),
                "frequency_count": seg.frequency_count,
                "monetary_value": round(seg.monetary_value, 2),
                "data_environment": c.data_environment,
            }
        )

    segments_list = []
    for s in summary_map.values():
        cnt = s["customer_count"]
        segments_list.append(
            {
                "segment_name": s["segment_name"],
                "customer_count": cnt,
                "total_revenue": round(s["total_revenue"], 2),
                "total_mrr": round(s["total_mrr"], 2),
                "avg_recency_days": round(s["recency_sum"] / cnt, 1),
                "avg_frequency": round(s["frequency_sum"] / cnt, 1),
            }
        )
    segments_list.sort(key=lambda x: x["customer_count"], reverse=True)
    return {
        "total_segmented": len(records),
        "segments": segments_list,
        "customers": records,
    }
