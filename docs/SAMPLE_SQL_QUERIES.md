# Sample Analytical SQL Queries

All queries in the RetainIQ SQL Analytics Lab run read-only against approved `vw_*` views with automatic `org_id` tenant isolation.

```sql
-- 1. Which customer segments have the lowest retention?
SELECT segment_name, customer_count, retention_rate_pct, churned_count, total_monetary_value
FROM vw_segment_performance
ORDER BY retention_rate_pct ASC;

-- 2. Which features are associated with repeat usage?
SELECT feature_name, category, unique_customers, total_uses, avg_uses_per_customer
FROM vw_feature_adoption_summary
ORDER BY avg_uses_per_customer DESC;

-- 3. Which subscription plans have the highest cancellation rate?
SELECT plan_name, total_subscriptions, active_count, canceled_count, payment_issue_count, cancellation_rate_pct
FROM vw_subscription_plan_metrics
ORDER BY cancellation_rate_pct DESC;

-- 4. Which customers have reduced their activity?
SELECT display_name, status, current_plan, days_since_last_activity, total_events, mrr_amount, segment_name
FROM vw_customer_summary
WHERE days_since_last_activity >= 14
ORDER BY mrr_amount DESC, days_since_last_activity DESC;

-- 5. How does retention differ across signup cohorts?
SELECT signup_cohort, cohort_size, currently_retained, churned_count, retained_pct
FROM vw_cohort_retention
ORDER BY signup_cohort ASC;
```
