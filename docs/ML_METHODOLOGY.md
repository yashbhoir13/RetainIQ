# RetainIQ ML Churn Prediction Methodology

## Separation of Historical and Live Data
- Baseline models train exclusively on an isolated historical dataset (`historical_telco_benchmark_v1`, or the public `WA_Fn-UseC_-Telco-Customer-Churn.csv` if placed in `backend/data/`).
- Live customer events are never mixed silently into historical training sets.
- Production-domain training is gated behind `check_production_training_readiness()` (minimum 200 live customers and 30 verified churn outcomes).

## Leakage-Safe Feature Set
1. `days_since_last_activity`
2. `login_frequency`
3. `session_frequency`
4. `feature_usage_frequency`
5. `activity_change_ratio` (last 14d vs prior 14d)
6. `subscription_plan_rank`
7. `subscription_age_months`
8. `billing_failures`
9. `support_interactions`
10. `previous_plan_changes`
11. `customer_tenure_months`

Future-leaking fields (e.g., `canceled_at`, `churn_reason`, `verified_churn`, post-churn events) are strictly excluded.

## Algorithms & Validation
- **Logistic Regression** (scaled, class-balanced)
- **Random Forest** (depth-limited, class-balanced)
- **XGBoost** (automatically included when `xgboost` is installed)
- **Validation Strategy**: Chronological 80/20 time-aware holdout split.
- **Metrics Logged**: Precision, Recall, F1-score, ROC-AUC, PR-AUC, Confusion Matrix, and ROC curve points.

## Responsible Interpretation
Every score stored in `churn_predictions` includes:
- `model_version_tag`
- `predicted_at` timestamp
- `data_completeness` indicator (0–100%)
- Top `contributing_features`
- Explicit disclaimer clarifying the score is a **model estimate**, not verified future churn.
