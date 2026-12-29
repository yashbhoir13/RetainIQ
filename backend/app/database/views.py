"""Read-only analytical SQL views compatible with PostgreSQL 16 and SQLite."""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Engine

APPROVED_ANALYTICAL_VIEWS = [
    "vw_customer_summary",
    "vw_segment_performance",
    "vw_feature_adoption_summary",
    "vw_subscription_plan_metrics",
    "vw_churn_risk_overview",
    "vw_recent_activity_trends",
    "vw_cohort_retention",
]

VIEW_DEFINITIONS: dict[str, str] = {
    "vw_customer_summary": """
        CREATE VIEW vw_customer_summary AS
        SELECT
            c.id AS customer_id,
            c.org_id,
            c.external_id,
            c.pseudonymous_id,
            c.display_name,
            c.status,
            c.verified_churn,
            c.acquisition_source,
            c.country,
            c.data_environment,
            c.is_test_data,
            c.first_seen_at,
            c.last_seen_at,
            COALESCE(p.current_plan, 'free') AS current_plan,
            COALESCE(p.mrr_amount, 0.0) AS mrr_amount,
            COALESCE(p.lifetime_revenue, 0.0) AS lifetime_revenue,
            COALESCE(p.total_events, 0) AS total_events,
            COALESCE(p.total_sessions, 0) AS total_sessions,
            COALESCE(p.distinct_features_used, 0) AS distinct_features_used,
            COALESCE(p.payment_failure_count, 0) AS payment_failure_count,
            COALESCE(p.support_ticket_count, 0) AS support_ticket_count,
            COALESCE(p.days_since_last_activity, 0.0) AS days_since_last_activity,
            COALESCE(p.tenure_days, 0.0) AS tenure_days,
            COALESCE(s.segment_name, p.rfm_segment, 'New customers') AS segment_name,
            COALESCE(s.rfm_code, p.rfm_score, '000') AS rfm_code
        FROM customers c
        LEFT JOIN customer_profiles p ON p.customer_id = c.id
        LEFT JOIN customer_segments s ON s.customer_id = c.id
    """,
    "vw_segment_performance": """
        CREATE VIEW vw_segment_performance AS
        SELECT
            s.org_id,
            s.data_environment,
            s.segment_name,
            COUNT(s.customer_id) AS customer_count,
            ROUND(AVG(s.recency_days), 2) AS avg_recency_days,
            ROUND(AVG(s.frequency_count), 2) AS avg_frequency,
            ROUND(SUM(s.monetary_value), 2) AS total_monetary_value,
            ROUND(AVG(s.monetary_value), 2) AS avg_monetary_value,
            SUM(CASE WHEN c.verified_churn = 1 OR c.status = 'churned' THEN 1 ELSE 0 END) AS churned_count,
            ROUND(
                100.0 * SUM(CASE WHEN c.verified_churn = 0 AND c.status != 'churned' THEN 1 ELSE 0 END)
                / NULLIF(COUNT(s.customer_id), 0),
                2
            ) AS retention_rate_pct
        FROM customer_segments s
        JOIN customers c ON c.id = s.customer_id
        GROUP BY s.org_id, s.data_environment, s.segment_name
    """,
    "vw_feature_adoption_summary": """
        CREATE VIEW vw_feature_adoption_summary AS
        SELECT
            fu.org_id,
            fu.data_environment,
            fu.feature_key,
            COALESCE(f.name, fu.feature_key) AS feature_name,
            COALESCE(f.category, 'general') AS category,
            COUNT(DISTINCT fu.customer_id) AS unique_customers,
            SUM(fu.usage_count) AS total_uses,
            ROUND(AVG(fu.usage_count), 2) AS avg_uses_per_customer,
            MAX(fu.last_used_at) AS last_used_at
        FROM feature_usage fu
        LEFT JOIN features f ON f.org_id = fu.org_id AND f.key = fu.feature_key
        GROUP BY fu.org_id, fu.data_environment, fu.feature_key, f.name, f.category
    """,
    "vw_subscription_plan_metrics": """
        CREATE VIEW vw_subscription_plan_metrics AS
        SELECT
            org_id,
            data_environment,
            plan_name,
            COUNT(*) AS total_subscriptions,
            SUM(CASE WHEN status IN ('active', 'trialing') THEN 1 ELSE 0 END) AS active_count,
            SUM(CASE WHEN status = 'canceled' THEN 1 ELSE 0 END) AS canceled_count,
            SUM(CASE WHEN status IN ('past_due', 'unpaid') THEN 1 ELSE 0 END) AS payment_issue_count,
            ROUND(SUM(CASE WHEN status IN ('active', 'trialing') THEN mrr_amount ELSE 0 END), 2) AS active_mrr,
            ROUND(
                100.0 * SUM(CASE WHEN status = 'canceled' THEN 1 ELSE 0 END)
                / NULLIF(COUNT(*), 0),
                2
            ) AS cancellation_rate_pct
        FROM subscriptions
        GROUP BY org_id, data_environment, plan_name
    """,
    "vw_churn_risk_overview": """
        CREATE VIEW vw_churn_risk_overview AS
        SELECT
            cp.org_id,
            cp.data_environment,
            cp.risk_category,
            cp.model_version_tag,
            COUNT(*) AS customer_count,
            ROUND(AVG(cp.churn_probability), 4) AS avg_churn_probability,
            ROUND(MIN(cp.churn_probability), 4) AS min_churn_probability,
            ROUND(MAX(cp.churn_probability), 4) AS max_churn_probability,
            ROUND(AVG(cp.data_completeness), 3) AS avg_data_completeness,
            MAX(cp.predicted_at) AS last_predicted_at
        FROM churn_predictions cp
        GROUP BY cp.org_id, cp.data_environment, cp.risk_category, cp.model_version_tag
    """,
    "vw_recent_activity_trends": """
        CREATE VIEW vw_recent_activity_trends AS
        SELECT
            org_id,
            data_environment,
            SUBSTR(CAST(event_timestamp AS TEXT), 1, 10) AS event_date,
            event_name,
            source,
            COUNT(*) AS event_count,
            COUNT(DISTINCT distinct_id) AS unique_actors
        FROM customer_events
        GROUP BY org_id, data_environment, SUBSTR(CAST(event_timestamp AS TEXT), 1, 10), event_name, source
    """,
    "vw_cohort_retention": """
        CREATE VIEW vw_cohort_retention AS
        SELECT
            c.org_id,
            c.data_environment,
            SUBSTR(CAST(c.first_seen_at AS TEXT), 1, 7) AS signup_cohort,
            COUNT(DISTINCT c.id) AS cohort_size,
            SUM(CASE WHEN c.verified_churn = 0 AND c.status != 'churned' THEN 1 ELSE 0 END) AS currently_retained,
            SUM(CASE WHEN c.verified_churn = 1 OR c.status = 'churned' THEN 1 ELSE 0 END) AS churned_count,
            ROUND(
                100.0 * SUM(CASE WHEN c.verified_churn = 0 AND c.status != 'churned' THEN 1 ELSE 0 END)
                / NULLIF(COUNT(DISTINCT c.id), 0),
                2
            ) AS retained_pct
        FROM customers c
        GROUP BY c.org_id, c.data_environment, SUBSTR(CAST(c.first_seen_at AS TEXT), 1, 7)
    """,
}


def ensure_analytical_views(engine: Engine) -> None:
    """Drop and recreate read-only analytical views on PostgreSQL or SQLite."""
    dialect = engine.dialect.name
    with engine.begin() as conn:
        for view_name, ddl in VIEW_DEFINITIONS.items():
            # Convert SQLite TRUE/FALSE integer comparisons cleanly for PostgreSQL
            stmt = ddl
            if dialect == "postgresql":
                stmt = (
                    stmt.replace("verified_churn = 1", "verified_churn = TRUE")
                    .replace("verified_churn = 0", "verified_churn = FALSE")
                )
            conn.execute(text(f"DROP VIEW IF EXISTS {view_name}"))
            conn.execute(text(stmt))
