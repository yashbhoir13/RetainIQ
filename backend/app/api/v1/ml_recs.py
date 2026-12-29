"""Machine learning churn prediction and retention recommendations API routes."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_roles
from app.database.session import get_db
from app.ml.pipeline import (
    check_production_training_readiness,
    get_active_model,
    train_and_evaluate_baseline,
)
from app.ml.predictor import DISCLAIMER, score_customers
from app.models import (
    ChurnPrediction,
    Customer,
    CustomerProfile,
    ModelEvaluation,
    ModelVersion,
    RecommendationAction,
    RetentionRecommendation,
    User,
)
from app.schemas.all import RecommendationStatusUpdate
from app.services.audit import record_audit_log
from app.services.recommendations import generate_retention_recommendations

router = APIRouter(tags=["Churn ML & Recommendations"])


@router.get("/ml/overview")
def ml_overview(
    data_env: Optional[str] = Query(default="all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    active = get_active_model(db)
    models = db.execute(select(ModelVersion).order_by(ModelVersion.trained_at.desc()).limit(12)).scalars().all()
    evals = db.execute(select(ModelEvaluation).order_by(ModelEvaluation.evaluated_at.desc()).limit(12)).scalars().all()
    eval_by_mv = {e.model_version_id: e for e in evals}

    model_rows = []
    for m in models:
        ev = eval_by_mv.get(m.id)
        model_rows.append(
            {
                "id": m.id,
                "version_tag": m.version_tag,
                "algorithm": m.algorithm,
                "dataset_source": m.dataset_source,
                "dataset_type": m.dataset_type,
                "validation_strategy": m.validation_strategy,
                "training_rows": m.training_rows,
                "is_active": m.is_active,
                "trained_at": m.trained_at.isoformat(),
                "feature_importance": m.feature_importance,
                "evaluation": {
                    "precision": ev.precision_score,
                    "recall": ev.recall_score,
                    "f1_score": ev.f1_score,
                    "roc_auc": ev.roc_auc,
                    "pr_auc": ev.pr_auc,
                    "confusion_matrix": ev.confusion_matrix_json,
                    "roc_curve": ev.roc_curve_json,
                    "notes": ev.notes,
                }
                if ev
                else None,
            }
        )

    # Latest prediction per customer
    p_stmt = (
        select(ChurnPrediction, Customer, CustomerProfile)
        .join(Customer, Customer.id == ChurnPrediction.customer_id)
        .outerjoin(CustomerProfile, CustomerProfile.customer_id == Customer.id)
        .where(ChurnPrediction.org_id == current_user.org_id, Customer.status != "anonymized")
        .order_by(ChurnPrediction.predicted_at.desc())
    )
    if data_env and data_env != "all":
        p_stmt = p_stmt.where(Customer.data_environment == data_env)

    pred_rows = db.execute(p_stmt).all()
    latest: dict[str, dict] = {}
    dist = {"Low": 0, "Medium": 0, "High": 0}
    for pr, c, prof in pred_rows:
        if c.id in latest:
            continue
        dist[pr.risk_category] = dist.get(pr.risk_category, 0) + 1
        latest[c.id] = {
            "customer_id": c.id,
            "external_id": c.external_id,
            "display_name": c.display_name or c.pseudonymous_id,
            "plan": prof.current_plan if prof else "free",
            "mrr_amount": prof.mrr_amount if prof else 0.0,
            "churn_probability": pr.churn_probability,
            "risk_category": pr.risk_category,
            "contributing_features": pr.contributing_features,
            "data_completeness": pr.data_completeness,
            "model_version_tag": pr.model_version_tag,
            "predicted_at": pr.predicted_at.isoformat(),
            "disclaimer": pr.disclaimer,
            "data_environment": c.data_environment,
        }

    predictions = sorted(latest.values(), key=lambda x: x["churn_probability"], reverse=True)
    return {
        "disclaimer": DISCLAIMER,
        "readiness": check_production_training_readiness(db, current_user.org_id),
        "active_model": {
            "version_tag": active.version_tag,
            "algorithm": active.algorithm,
            "dataset_source": active.dataset_source,
            "dataset_type": active.dataset_type,
            "validation_strategy": active.validation_strategy,
            "trained_at": active.trained_at.isoformat(),
            "feature_importance": active.feature_importance,
        }
        if active
        else None,
        "models": model_rows,
        "risk_distribution": [{"category": k, "count": v} for k, v in dist.items()],
        "predictions": predictions,
    }


@router.post("/ml/train-baseline")
def train_baseline(
    current_user: User = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    result = train_and_evaluate_baseline(db, org_id=None)
    record_audit_log(
        db,
        org_id=current_user.org_id,
        user_id=current_user.id,
        action="ml.train_baseline",
        resource_type="model_version",
        resource_id=result.get("active_model"),
    )
    db.commit()
    return result


@router.post("/ml/predict")
def run_predictions(
    data_env: Optional[str] = Query(default="all"),
    current_user: User = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    result = score_customers(db, current_user.org_id, data_env)
    record_audit_log(
        db,
        org_id=current_user.org_id,
        user_id=current_user.id,
        action="ml.batch_predict",
        resource_type="churn_prediction",
        details=result,
    )
    db.commit()
    return result


@router.get("/recommendations")
def list_recommendations(
    status: Optional[str] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    data_env: Optional[str] = Query(default="all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(RetentionRecommendation, Customer)
        .join(Customer, Customer.id == RetentionRecommendation.customer_id)
        .where(RetentionRecommendation.org_id == current_user.org_id)
        .order_by(RetentionRecommendation.created_at.desc())
    )
    if status and status != "all":
        stmt = stmt.where(RetentionRecommendation.status == status)
    if priority and priority != "all":
        stmt = stmt.where(RetentionRecommendation.priority == priority)
    if data_env and data_env != "all":
        stmt = stmt.where(RetentionRecommendation.data_environment == data_env)

    rows = db.execute(stmt).all()
    items = []
    for r, c in rows:
        actions = db.execute(
            select(RecommendationAction)
            .where(RecommendationAction.recommendation_id == r.id)
            .order_by(RecommendationAction.acted_at.desc())
        ).scalars().all()
        items.append(
            {
                "id": r.id,
                "customer_id": c.id,
                "customer_name": c.display_name or c.pseudonymous_id,
                "external_id": c.external_id,
                "rule_key": r.rule_key,
                "title": r.title,
                "recommended_action": r.recommended_action,
                "reason": r.reason,
                "evidence": r.evidence_json,
                "customer_segment": r.customer_segment,
                "priority": r.priority,
                "status": r.status,
                "requires_human_approval": r.requires_human_approval,
                "data_environment": r.data_environment,
                "created_at": r.created_at.isoformat(),
                "action_history": [
                    {
                        "previous_status": a.previous_status,
                        "new_status": a.new_status,
                        "note": a.note,
                        "acted_at": a.acted_at.isoformat(),
                    }
                    for a in actions
                ],
            }
        )
    return {"count": len(items), "recommendations": items}


@router.post("/recommendations/generate")
def generate_recommendations(
    data_env: Optional[str] = Query(default="all"),
    current_user: User = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    return generate_retention_recommendations(db, current_user.org_id, data_env)


@router.patch("/recommendations/{rec_id}/status")
def update_recommendation_status(
    rec_id: str,
    payload: RecommendationStatusUpdate,
    current_user: User = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    rec = db.execute(
        select(RetentionRecommendation).where(
            RetentionRecommendation.id == rec_id,
            RetentionRecommendation.org_id == current_user.org_id,
        )
    ).scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found")

    prev = rec.status
    rec.status = payload.status
    db.add(
        RecommendationAction(
            org_id=current_user.org_id,
            recommendation_id=rec.id,
            user_id=current_user.id,
            previous_status=prev,
            new_status=payload.status,
            note=payload.note,
        )
    )
    record_audit_log(
        db,
        org_id=current_user.org_id,
        user_id=current_user.id,
        action="recommendation.status_updated",
        resource_type="retention_recommendation",
        resource_id=rec.id,
        details={"previous": prev, "new": payload.status, "note": payload.note},
    )
    db.commit()
    return {"id": rec.id, "previous_status": prev, "status": rec.status}
