# RetainIQ — Real-Time Customer Retention & Churn Intelligence Platform

RetainIQ is a full-stack SaaS data analytics and machine learning platform built with **FastAPI**, **SQLAlchemy 2.0**, **PostgreSQL 16** (with seamless local SQLite fallback for Docker-free development), **Scikit-learn**, **React + TypeScript**, **Tailwind CSS**, and **Recharts**.

It ingests real browser interactions via its instrumented JS SDK (`retainiq-sdk.js`), handles verified **Stripe billing webhooks** (test & live mode), supports optional **PostHog** forwarding and **HubSpot CRM** sync, computes documented retention/cohort/RFM metrics, scores churn risk using leakage-safe baseline ML models, streams live activity via **Server-Sent Events (SSE)**, and enforces **India DPDP**-aligned consent, export, and right-to-erasure controls.

---

## Architecture

```
PulseFlow Demo SaaS / Instrumented Website (retainiq-sdk.js)
        │  POST /api/v1/events (X-API-Key or Bearer JWT)
        ▼
┌──────────────────────────────────────────────────────────┐
│                 FastAPI Backend (:8000)                  │
│  • Event Validation & Idempotency (event_id unique)      │
│  • Stripe Webhook HMAC-SHA256 Verification               │
│  • PostHog Forwarding & HubSpot CRM Connector            │
│  • Analytics Engine (14 KPIs, RFM, Cohorts, Funnels)     │
│  • ML Churn Pipeline (LogReg, RF, optional XGBoost)      │
│  • Transparent Retention Rules (human approval required) │
│  • Safe Read-Only SQL Lab (vw_* org-scoped views)        │
│  • SSE Live Broadcast (/api/v1/live/stream)              │
│  • Background Intelligence Worker                        │
└───────────────────────────┬──────────────────────────────┘
                            │ SQLAlchemy 2.0 + Alembic
                            ▼
            PostgreSQL 16 (26 tables + 7 views)
            (Local dev fallback: sqlite:///./retainiq.db)
```

---

## Features & Dashboard Pages (11 + Demo App + Privacy)

1. **Executive Overview** — 14 KPIs with documented formulas, active vs. inactive split, retention/churn trends, growth, high-risk estimate count, latest events.
2. **Customer Intelligence** — Searchable customer table + profile drawer (activity timeline, feature usage, subscription history, ML risk factors).
3. **Retention Analytics** — Daily/weekly/monthly retention curves, cohort retention heatmap, lifecycle breakdown, retention by plan & acquisition source.
4. **Churn Intelligence (ML)** — Risk distribution, baseline model evaluation table (Precision, Recall, F1, ROC-AUC, PR-AUC, Confusion Matrix), feature importance, predictions with model version & disclaimer.
5. **Customer Segmentation (RFM)** — Recency/Frequency/Monetary scoring across 7 lifecycle segments (never classifies inactivity alone as churn).
6. **Product Usage Analytics** — Most/least-used features, adoption rates, conversion funnel, drop-off analysis, session transitions.
7. **Subscription Analytics** — Active subs, cancellations (strictly separate from payment failures), failed payments, upgrades/downgrades, MRR trends, invoice status, test-mode badges.
8. **Retention Recommendations** — Rule-based actions grounded in observed records with approval workflow (`Pending → Approved → Completed / Dismissed`). Never sends automatic emails or modifies billing.
9. **Live Activity** — Real-time Server-Sent Events (SSE) stream of ingested events.
10. **Data Sources & Monitoring** — Truthful status (`not_configured` / `awaiting_events` / `connected` / `error`), ingestion counters, freshness, webhook delivery logs, credential encryption.
11. **SQL Analytics Lab** — Read-only `SELECT` editor restricted to approved `vw_*` analytical views with tenant isolation and audit logging.
12. **PulseFlow Demo SaaS App** — Real instrumented web app sending actual browser events via `window.RetainIQ.track()`.
13. **Privacy & API Keys** — `X-API-Key` lifecycle management, DPDP consent/retention policy controls, demo data cleanup, and audit log viewer.

---

## Quick Start

### Option A: Docker Compose (Recommended — PostgreSQL 16)

```bash
cp .env.example .env
# Update SECRET_KEY and POSTGRES_PASSWORD in .env
docker compose up --build
```
- Frontend: http://localhost:3000
- Backend API & Swagger docs: http://localhost:8000/docs

### Option B: Local Development (No Docker Required)

**Backend:**
```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
Without `DATABASE_URL` set, RetainIQ uses `sqlite:///./retainiq.db` automatically while remaining 100% PostgreSQL 16 compatible.

**Frontend:**
```bash
cd frontend
npm install
npm run dev
```
Open http://localhost:5173

**Default Bootstrap Admin Account:**
- Email: `admin@retainiq.local`
- Password: `ChangeMeNow!123`

*(Change immediately in `.env` for any shared or production deployment.)*

---

## External Integrations Setup

### PostHog
1. Open **Data Sources → PostHog Analytics → Configure Credentials**.
2. Enter your Project API Key (`phc_...`) and Host (e.g., `https://app.posthog.com`).
3. RetainIQ runs a real `/decide/` check and marks status `connected` **only** if PostHog accepts it.

### Stripe Billing Webhooks (Test Mode)
1. Configure your Webhook Signing Secret (`whsec_...`) in **Data Sources → Stripe Billing Webhooks** or `.env` (`STRIPE_WEBHOOK_SECRET`).
2. Forward test webhooks locally with Stripe CLI:
   ```bash
   stripe listen --forward-to http://localhost:8000/api/v1/webhooks/stripe
   ```
3. Supported events: `customer.subscription.created`, `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.paid`, `invoice.payment_failed`, `checkout.session.completed`.
4. Records with `livemode=false` are automatically labeled as test data.

### HubSpot CRM (Optional)
1. Create a HubSpot Private App with `crm.objects.contacts.read` and `crm.objects.deals.read`.
2. Enter the token (`pat-...`) in **Data Sources → HubSpot CRM** and click **Save & Verify**.
3. Click **Sync HubSpot Now** to pull authorized contacts and deals.

---

## Database Migrations

```bash
alembic -c migrations/alembic.ini upgrade head
```
Schema includes all 26 relational tables (`organizations`, `users`, `api_keys`, `customers`, `customer_profiles`, `customer_events`, `sessions`, `features`, `feature_usage`, `subscriptions`, `subscription_history`, `invoices`, `payment_events`, `support_interactions`, `customer_segments`, `model_versions`, `model_evaluations`, `churn_predictions`, `retention_recommendations`, `recommendation_actions`, `provider_connections`, `webhook_events`, `ingestion_logs`, `data_sync_status`, `audit_logs`, `consent_records`) plus 7 read-only analytical views (`vw_*`).

---

## Running Tests

```bash
cd backend
pytest -v
```

---

## Additional Documentation

- [API Examples](docs/API_EXAMPLES.md)
- [Sample SQL Queries](docs/SAMPLE_SQL_QUERIES.md)
- [ML Methodology & Leakage Prevention](docs/ML_METHODOLOGY.md)
