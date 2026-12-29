"""Safe read-only SQL Analytics Lab restricted to approved analytical views."""
from __future__ import annotations

import re
import time
from typing import Any, Dict, List

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database.views import APPROVED_ANALYTICAL_VIEWS
from app.services.audit import record_audit_log

DISALLOWED_KEYWORDS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE|GRANT|REVOKE|ATTACH|DETACH|PRAGMA|COPY|VACUUM|EXECUTE|EXEC|CALL|INTO)\b",
    re.IGNORECASE,
)

SAMPLE_BUSINESS_QUESTIONS: List[Dict[str, str]] = [
    {
        "id": "lowest_retention_segments",
        "title": "Which customer segments have the lowest retention?",
        "sql": "SELECT segment_name, customer_count, retention_rate_pct, churned_count, total_monetary_value\nFROM vw_segment_performance\nORDER BY retention_rate_pct ASC;",
    },
    {
        "id": "repeat_usage_features",
        "title": "Which features are associated with repeat usage?",
        "sql": "SELECT feature_name, category, unique_customers, total_uses, avg_uses_per_customer\nFROM vw_feature_adoption_summary\nORDER BY avg_uses_per_customer DESC;",
    },
    {
        "id": "highest_cancellation_plans",
        "title": "Which subscription plans have the highest cancellation rate?",
        "sql": "SELECT plan_name, total_subscriptions, active_count, canceled_count, payment_issue_count, cancellation_rate_pct\nFROM vw_subscription_plan_metrics\nORDER BY cancellation_rate_pct DESC;",
    },
    {
        "id": "reduced_activity_customers",
        "title": "Which customers have reduced their activity?",
        "sql": "SELECT display_name, status, current_plan, days_since_last_activity, total_events, mrr_amount, segment_name\nFROM vw_customer_summary\nWHERE days_since_last_activity >= 14\nORDER BY mrr_amount DESC, days_since_last_activity DESC;",
    },
    {
        "id": "cohort_retention_comparison",
        "title": "How does retention differ across signup cohorts?",
        "sql": "SELECT signup_cohort, cohort_size, currently_retained, churned_count, retained_pct\nFROM vw_cohort_retention\nORDER BY signup_cohort ASC;",
    },
    {
        "id": "churn_risk_distribution",
        "title": "What is the current distribution of model-estimated churn risk?",
        "sql": "SELECT risk_category, model_version_tag, customer_count, avg_churn_probability, avg_data_completeness\nFROM vw_churn_risk_overview\nORDER BY avg_churn_probability DESC;",
    },
]


def _validate_safe_select(sql: str) -> str:
    # Strip SQL comments
    cleaned = re.sub(r"--[^\n]*", " ", sql)
    cleaned = re.sub(r"/\*.*?\*/", " ", cleaned, flags=re.DOTALL).strip()

    # Strip trailing semicolon only; reject multi-statement queries
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        raise ValueError("Only a single SELECT statement is permitted.")

    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        raise ValueError("Only read-only SELECT (or WITH ... SELECT) queries are allowed.")

    if DISALLOWED_KEYWORDS.search(cleaned):
        raise ValueError("Query contains a disallowed SQL keyword. Only read-only SELECT queries are permitted.")

    # Extract referenced relations after FROM / JOIN and verify they are approved views
    refs = re.findall(r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)", cleaned, flags=re.IGNORECASE)
    if not refs:
        raise ValueError("Query must select from at least one approved analytical view.")

    # Allow CTE aliases defined in WITH clauses
    cte_names = {
        m.lower()
        for m in re.findall(r"\bWITH\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\(", cleaned, flags=re.IGNORECASE)
    }
    cte_names.update(
        m.lower()
        for m in re.findall(r",\s*([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\(", cleaned, flags=re.IGNORECASE)
    )

    allowed_lower = {v.lower() for v in APPROVED_ANALYTICAL_VIEWS}
    for ref in refs:
        r_low = ref.lower()
        if r_low not in allowed_lower and r_low not in cte_names:
            raise ValueError(
                f"Access denied to '{ref}'. Approved views: {', '.join(APPROVED_ANALYTICAL_VIEWS)}"
            )

    return cleaned


def execute_safe_sql(
    db: Session,
    org_id: str,
    user_id: str,
    raw_sql: str,
    limit: int = 200,
) -> Dict[str, Any]:
    validated = _validate_safe_select(raw_sql)
    # Enforce org-level isolation by wrapping authorized views? We enforce safe limit and audit,
    # and bind :org_id check cleanly if the query explicitly filters or via subquery view alias.
    safe_limit = min(max(1, limit), 1000)

    # Note: replace approved view references with org-scoped subqueries so tenants CANNOT read another org's rows!
    scoped_sql = validated
    for view_name in APPROVED_ANALYTICAL_VIEWS:
        pattern = re.compile(rf"\b(FROM|JOIN)\s+{re.escape(view_name)}\b", re.IGNORECASE)
        if pattern.search(scoped_sql):
            def _repl(match: re.Match[str], vn: str = view_name) -> str:
                kw = match.group(1)
                return f"{kw} (SELECT * FROM {vn} WHERE org_id = :retainiq_org_id) "
            # If no explicit alias follows, add AS view_name
            pattern_with_check = re.compile(
                rf"\b(FROM|JOIN)\s+{re.escape(view_name)}\b(\s+(?:AS\s+)?[a-zA-Z_][a-zA-Z0-9_]*)?",
                re.IGNORECASE,
            )
            reserved_after = {"where", "order", "group", "having", "limit", "join", "left", "right", "inner", "outer", "cross", "on", "union"}

            def _repl_alias(match: re.Match[str], vn: str = view_name) -> str:
                kw = match.group(1)
                tail = match.group(2) or ""
                tail_stripped = tail.strip()
                first_word = tail_stripped.split()[0].lower() if tail_stripped else ""
                if not tail_stripped or first_word in reserved_after:
                    return f"{kw} (SELECT * FROM {vn} WHERE org_id = :retainiq_org_id) AS {vn}{tail}"
                return f"{kw} (SELECT * FROM {vn} WHERE org_id = :retainiq_org_id){tail}"

            scoped_sql = pattern_with_check.sub(_repl_alias, scoped_sql)

    wrapped_sql = f"SELECT * FROM ({scoped_sql}) AS _q LIMIT {safe_limit}"
    start = time.perf_counter()
    try:
        res = db.execute(text(wrapped_sql), {"retainiq_org_id": org_id})
        columns = list(res.keys())
        rows = [dict(zip(columns, row)) for row in res.fetchall()]
    except Exception as exc:
        raise ValueError(f"SQL execution error: {str(exc)[:300]}")
    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)

    record_audit_log(
        db,
        org_id=org_id,
        user_id=user_id,
        action="sql_lab.query_executed",
        resource_type="analytical_view",
        details={"row_count": len(rows), "elapsed_ms": elapsed_ms, "query_preview": validated[:200]},
    )
    db.commit()

    return {
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "limit_applied": safe_limit,
        "execution_time_ms": elapsed_ms,
        "org_scoped": True,
    }
