"""Churn ML training and evaluation pipeline (Logistic Regression, Random Forest, optional XGBoost)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.dataset import FEATURE_COLUMNS, load_historical_churn_dataset
from app.models import Customer, ModelEvaluation, ModelVersion

# Optional XGBoost
try:
    from xgboost import XGBClassifier  # type: ignore

    HAS_XGBOOST = True
except Exception:
    HAS_XGBOOST = False

MIN_LIVE_PRODUCTION_CUSTOMERS = 200
MIN_VERIFIED_CHURN_EXAMPLES = 30


def check_production_training_readiness(db: Session, org_id: str) -> Dict[str, Any]:
    """Verify whether enough real customer histories and verified churn outcomes exist."""
    live_customers = db.execute(
        select(Customer).where(
            Customer.org_id == org_id,
            Customer.data_environment == "production",
            Customer.status != "anonymized",
        )
    ).scalars().all()
    total_live = len(live_customers)
    verified_churn = sum(1 for c in live_customers if c.verified_churn)
    ready = total_live >= MIN_LIVE_PRODUCTION_CUSTOMERS and verified_churn >= MIN_VERIFIED_CHURN_EXAMPLES
    return {
        "ready": ready,
        "live_customers": total_live,
        "required_live_customers": MIN_LIVE_PRODUCTION_CUSTOMERS,
        "verified_churn_outcomes": verified_churn,
        "required_verified_churn": MIN_VERIFIED_CHURN_EXAMPLES,
        "xgboost_available": HAS_XGBOOST,
        "message": (
            "Eligible for production-domain churn model training."
            if ready
            else "Insufficient verified live churn history; using isolated historical baseline model."
        ),
    }


def train_and_evaluate_baseline(db: Session, org_id: str | None = None) -> Dict[str, Any]:
    """Train Logistic Regression, Random Forest, and (if installed) XGBoost on historical benchmark data."""
    df, dataset_source, dataset_notes = load_historical_churn_dataset(settings.data_dir)

    # Time-aware chronological split (first 80% train, most recent 20% test) to prevent future leakage
    split_idx = int(len(df) * 0.80)
    train_df = df.iloc[:split_idx]
    test_df = df.iloc[split_idx:]

    X_train = train_df[FEATURE_COLUMNS].astype(float)
    y_train = train_df["target_churn"].astype(int)
    X_test = test_df[FEATURE_COLUMNS].astype(float)
    y_test = test_df["target_churn"].astype(int)

    candidates: List[tuple[str, Any, Dict[str, Any]]] = [
        (
            "logistic_regression",
            Pipeline([("scaler", StandardScaler()), ("clf", LogisticRegression(max_iter=1000, C=0.8, class_weight="balanced", random_state=42))]),
            {"C": 0.8, "class_weight": "balanced", "max_iter": 1000},
        ),
        (
            "random_forest",
            RandomForestClassifier(
                n_estimators=180,
                max_depth=7,
                min_samples_leaf=8,
                class_weight="balanced",
                random_state=42,
                n_jobs=1,
            ),
            {"n_estimators": 180, "max_depth": 7, "min_samples_leaf": 8, "class_weight": "balanced"},
        ),
    ]
    if HAS_XGBOOST:
        candidates.append(
            (
                "xgboost",
                XGBClassifier(
                    n_estimators=140,
                    max_depth=4,
                    learning_rate=0.06,
                    subsample=0.85,
                    eval_metric="logloss",
                    random_state=42,
                ),
                {"n_estimators": 140, "max_depth": 4, "learning_rate": 0.06},
            )
        )

    timestamp_tag = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    results: List[Dict[str, Any]] = []
    best_model_row: ModelVersion | None = None
    best_score = -1.0

    for algo_name, estimator, params in candidates:
        estimator.fit(X_train, y_train)
        proba = estimator.predict_proba(X_test)[:, 1]
        preds = (proba >= 0.50).astype(int)

        prec = float(precision_score(y_test, preds, zero_division=0))
        rec = float(recall_score(y_test, preds, zero_division=0))
        f1 = float(f1_score(y_test, preds, zero_division=0))
        roc = float(roc_auc_score(y_test, proba)) if len(np.unique(y_test)) > 1 else 0.5
        pr = float(average_precision_score(y_test, proba)) if len(np.unique(y_test)) > 1 else 0.0
        cm = confusion_matrix(y_test, preds).tolist()

        # Sample ROC curve points for lightweight frontend charting
        fpr, tpr, _ = roc_curve(y_test, proba)
        step = max(1, len(fpr) // 25)
        roc_points = [
            {"fpr": round(float(f), 3), "tpr": round(float(t), 3)}
            for f, t in zip(fpr[::step], tpr[::step])
        ]
        if roc_points[-1]["fpr"] != 1.0:
            roc_points.append({"fpr": 1.0, "tpr": 1.0})

        # Extract feature importance cleanly
        importance: Dict[str, float] = {}
        if algo_name == "logistic_regression":
            coefs = np.abs(estimator.named_steps["clf"].coef_[0])
            norm = float(coefs.sum()) or 1.0
            for col, val in zip(FEATURE_COLUMNS, coefs):
                importance[col] = round(float(val / norm), 4)
        elif hasattr(estimator, "feature_importances_"):
            imps = estimator.feature_importances_
            norm = float(np.sum(imps)) or 1.0
            for col, val in zip(FEATURE_COLUMNS, imps):
                importance[col] = round(float(val / norm), 4)

        importance = dict(sorted(importance.items(), key=lambda kv: kv[1], reverse=True))

        version_tag = f"{algo_name}-hist-{timestamp_tag}"
        artifact_path = settings.ml_artifacts_dir / f"{version_tag}.joblib"
        joblib.dump(estimator, artifact_path)

        mv = ModelVersion(
            org_id=org_id,
            version_tag=version_tag,
            algorithm=algo_name,
            dataset_source=dataset_source,
            dataset_type="historical",
            artifact_path=str(artifact_path),
            feature_names=FEATURE_COLUMNS,
            feature_importance=importance,
            hyperparameters=params,
            training_rows=len(train_df),
            validation_strategy="chronological_80_20_holdout",
            is_active=False,
        )
        db.add(mv)
        db.flush()

        ev = ModelEvaluation(
            model_version_id=mv.id,
            algorithm=algo_name,
            precision_score=round(prec, 4),
            recall_score=round(rec, 4),
            f1_score=round(f1, 4),
            roc_auc=round(roc, 4),
            pr_auc=round(pr, 4),
            confusion_matrix_json=cm,
            roc_curve_json=roc_points,
            notes=dataset_notes,
        )
        db.add(ev)
        db.flush()

        composite = roc * 0.55 + pr * 0.25 + f1 * 0.20
        if composite > best_score:
            best_score = composite
            best_model_row = mv

        results.append(
            {
                "model_version_id": mv.id,
                "version_tag": version_tag,
                "algorithm": algo_name,
                "precision": round(prec, 4),
                "recall": round(rec, 4),
                "f1_score": round(f1, 4),
                "roc_auc": round(roc, 4),
                "pr_auc": round(pr, 4),
                "confusion_matrix": cm,
                "feature_importance": importance,
            }
        )

    # Mark winning model active among historical models
    prev_active = db.execute(select(ModelVersion).where(ModelVersion.is_active.is_(True))).scalars().all()
    for pa in prev_active:
        pa.is_active = False
    if best_model_row:
        best_model_row.is_active = True

    db.commit()
    return {
        "dataset_source": dataset_source,
        "dataset_notes": dataset_notes,
        "xgboost_included": HAS_XGBOOST,
        "active_model": best_model_row.version_tag if best_model_row else None,
        "evaluations": results,
    }


def get_active_model(db: Session) -> ModelVersion | None:
    return db.execute(
        select(ModelVersion)
        .where(ModelVersion.is_active.is_(True))
        .order_by(ModelVersion.trained_at.desc())
    ).scalars().first()
