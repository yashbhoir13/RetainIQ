"""Churn risk scoring for eligible customers with feature attribution and completeness indicators."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ml.dataset import FEATURE_COLUMNS
from app.ml.pipeline import get_active_model, train_and_evaluate_baseline
from app.models import ChurnPrediction, Customer, CustomerEvent, CustomerProfile, Subscription

PLAN_RANK_MAP = {"free": 0.0, "starter": 1.0, "basic": 1.0, "pro": 2.0, "growth": 2.0, "business": 3.0, "enterprise": 4.0}
DISCLAIMER = "Model-estimated churn risk probability based on historical baseline patterns; not verified future churn."


def _utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def score_customers(db: Session, org_id: str, data_env: Optional[str] = None) -> Dict[str, Any]:
    active_model = get_active_model(db)
    if not active_model or not active_model.artifact_path or not Path(active_model.artifact_path).exists():
        train_and_evaluate_baseline(db, org_id=None)
        active_model = get_active_model(db)
    if not active_model or not active_model.artifact_path:
        raise RuntimeError("No trained churn model artifact available")

    estimator = joblib.load(active_model.artifact_path)
    importances = active_model.feature_importance or {}
    now = datetime.now(timezone.utc)

    c_stmt = (
        select(Customer, CustomerProfile, Subscription)
        .outerjoin(CustomerProfile, CustomerProfile.customer_id == Customer.id)
        .outerjoin(Subscription, Subscription.customer_id == Customer.id)
        .where(Customer.org_id == org_id, Customer.status != "anonymized")
    )
    if data_env and data_env != "all":
        c_stmt = c_stmt.where(Customer.data_environment == data_env)

    rows = db.execute(c_stmt).all()
    seen: set[str] = set()
    scored_count = 0

    for cust, profile, sub in rows:
        if cust.id in seen:
            continue
        seen.add(cust.id)
        if not profile:
            continue

        # Build feature row strictly from historical-to-now observations (no future leakage)
        last_seen = _utc(cust.last_seen_at)
        first_seen = _utc(cust.first_seen_at)
        days_since = max(0.0, (now - last_seen).total_seconds() / 86400.0) if last_seen else 30.0
        tenure_months = max(0.1, (now - first_seen).total_seconds() / (86400.0 * 30.0)) if first_seen else 0.1

        # Activity change over time: last 14d vs prior 14d
        d14 = now - timedelta(days=14)
        d28 = now - timedelta(days=28)
        ev_dates = db.execute(
            select(CustomerEvent.event_timestamp).where(
                CustomerEvent.org_id == org_id,
                CustomerEvent.customer_id == cust.id,
                CustomerEvent.event_timestamp >= d28,
            )
        ).scalars().all()
        recent_14 = sum(1 for ts in ev_dates if _utc(ts) >= d14)
        prior_14 = sum(1 for ts in ev_dates if _utc(ts) < d14)
        if prior_14 > 0:
            activity_change = float(np.clip(recent_14 / prior_14, 0.05, 2.5))
        elif recent_14 > 0:
            activity_change = 1.2
        else:
            activity_change = 0.5 if days_since > 14 else 1.0

        plan_str = (profile.current_plan or "free").lower()
        plan_rank = PLAN_RANK_MAP.get(plan_str, 1.0 if profile.mrr_amount > 0 else 0.0)
        sub_age_months = tenure_months if sub else 0.0

        feature_dict = {
            "days_since_last_activity": round(days_since, 2),
            "login_frequency": round(float(profile.total_logins) / max(0.5, tenure_months), 2),
            "session_frequency": round(float(profile.total_sessions) / max(0.5, tenure_months), 2),
            "feature_usage_frequency": round(float(profile.total_events) / max(0.5, tenure_months), 2),
            "activity_change_ratio": round(activity_change, 3),
            "subscription_plan_rank": plan_rank,
            "subscription_age_months": round(sub_age_months, 2),
            "billing_failures": float(profile.payment_failure_count),
            "support_interactions": float(profile.support_ticket_count),
            "previous_plan_changes": float(profile.plan_change_count),
            "customer_tenure_months": round(tenure_months, 2),
        }

        # Data completeness score (tracks how many real signals are populated)
        signals = [
            cust.last_seen_at is not None,
            profile.total_events >= 3,
            profile.total_sessions >= 1,
            sub is not None,
            profile.distinct_features_used >= 1,
            cust.country is not None,
            cust.acquisition_source is not None,
        ]
        completeness = round(sum(1 for s in signals if s) / len(signals), 2)

        X_row = pd.DataFrame([[feature_dict[c] for c in FEATURE_COLUMNS]], columns=FEATURE_COLUMNS)
        prob = float(np.clip(estimator.predict_proba(X_row)[0, 1], 0.01, 0.99))
        if prob >= 0.65:
            risk = "High"
        elif prob >= 0.35:
            risk = "Medium"
        else:
            risk = "Low"

        # Explainable contributing signals ranked by impact
        drivers = _compute_contributing_features(feature_dict, importances)

        pred = ChurnPrediction(
            org_id=org_id,
            customer_id=cust.id,
            model_version_id=active_model.id,
            model_version_tag=active_model.version_tag,
            churn_probability=round(prob, 4),
            risk_category=risk,
            contributing_features=drivers,
            data_completeness=completeness,
            disclaimer=DISCLAIMER,
            predicted_at=now,
            data_environment=cust.data_environment,
        )
        db.add(pred)
        scored_count += 1

    db.commit()
    return {
        "scored_customers": scored_count,
        "model_version_tag": active_model.version_tag,
        "algorithm": active_model.algorithm,
        "dataset_type": active_model.dataset_type,
        "predicted_at": now.isoformat(),
    }


def _compute_contributing_features(features: Dict[str, float], importances: Dict[str, float]) -> List[Dict[str, Any]]:
    contributions: List[Dict[str, Any]] = []
    checks = [
        ("days_since_last_activity", features["days_since_last_activity"], "Inactivity duration (days)", features["days_since_last_activity"] > 14, "increases_risk"),
        ("billing_failures", features["billing_failures"], "Failed billing attempts", features["billing_failures"] >= 1, "increases_risk"),
        ("activity_change_ratio", features["activity_change_ratio"], "Recent vs prior activity ratio", features["activity_change_ratio"] < 0.75, "increases_risk"),
        ("support_interactions", features["support_interactions"], "Support / help center interactions", features["support_interactions"] >= 2, "increases_risk"),
        ("feature_usage_frequency", features["feature_usage_frequency"], "Monthly feature usage frequency", features["feature_usage_frequency"] >= 10, "reduces_risk"),
        ("subscription_plan_rank", features["subscription_plan_rank"], "Subscription plan tier", features["subscription_plan_rank"] >= 2, "reduces_risk"),
        ("customer_tenure_months", features["customer_tenure_months"], "Customer tenure (months)", features["customer_tenure_months"] >= 6, "reduces_risk"),
    ]
    for key, val, label, triggered, direction in checks:
        weight = float(importances.get(key, 0.08))
        contributions.append(
            {
                "feature": key,
                "label": label,
                "value": val,
                "model_weight": round(weight, 3),
                "direction": direction if triggered else "neutral",
                "score": round(weight * (2.0 if triggered else 0.5), 3),
            }
        )
    contributions.sort(key=lambda x: x["score"], reverse=True)
    return contributions[:5]
