# RetainIQ API Examples

## 1. Authenticate (Obtain JWT)
```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@retainiq.local","password":"ChangeMeNow!123"}'
```

## 2. Ingest a Real Event (`POST /api/v1/events`)
```bash
curl -X POST http://localhost:8000/api/v1/events \
  -H "Content-Type: application/json" \
  -H "X-API-Key: riq_live_your_key_here" \
  -d '{
    "event_id": "evt_1234567890",
    "distinct_id": "acct_42",
    "event_name": "feature_used",
    "event_timestamp": "2026-12-29T12:00:00Z",
    "session_id": "sess_abc",
    "page_or_feature": "workflow_builder",
    "properties": {"feature": "workflow_builder", "plan": "pro", "country": "India"},
    "source": "web_sdk"
  }'
```
Sending the same `event_id` again returns `{"status": "duplicate"}` safely.

## 3. Train Baseline Churn Models
```bash
curl -X POST http://localhost:8000/api/v1/ml/train-baseline \
  -H "Authorization: Bearer <JWT>"
```

## 4. Execute Safe Read-Only SQL Query
```bash
curl -X POST http://localhost:8000/api/v1/sql-lab/execute \
  -H "Authorization: Bearer <JWT>" \
  -H "Content-Type: application/json" \
  -d '{"query":"SELECT segment_name, customer_count, retention_rate_pct FROM vw_segment_performance"}'
```
