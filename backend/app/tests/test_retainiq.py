"""Comprehensive automated test suite for RetainIQ."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Point tests at an isolated temporary SQLite database before importing app
TMP_DB = Path(tempfile.gettempdir()) / f"retainiq_test_{os.getpid()}.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TMP_DB.as_posix()}"
os.environ["WORKER_ENABLED"] = "false"
os.environ["STRIPE_WEBHOOK_SECRET"] = "whsec_test_secret_12345"

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.main import app  # noqa: E402
from app.database.session import Base, engine  # noqa: E402
from app.database.views import ensure_analytical_views  # noqa: E402


@pytest.fixture(scope="module")
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    ensure_analytical_views(engine)
    with TestClient(app) as c:
        yield c
    if TMP_DB.exists():
        try:
            TMP_DB.unlink()
        except OSError:
            pass


def _sign_stripe(payload_bytes: bytes, secret: str = "whsec_test_secret_12345") -> str:
    ts = str(int(time.time()))
    signed = f"{ts}.".encode("utf-8") + payload_bytes
    sig = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_health_and_default_login(client: TestClient):
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    # Reject unauthenticated protected access
    assert client.get("/api/v1/analytics/overview").status_code == 401

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@retainiq.local", "password": "ChangeMeNow!123"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    assert token

    # Verify default connectors are NOT falsely shown as connected
    ds = client.get("/api/v1/data-sources", headers=_auth_header(token))
    assert ds.status_code == 200
    by_provider = {s["provider"]: s for s in ds.json()["sources"]}
    assert by_provider["hubspot"]["status"] == "not_configured"
    assert by_provider["posthog"]["status"] == "not_configured"


def test_register_and_org_isolation(client: TestClient):
    # Org A
    r_a = client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@orga.test",
            "password": "StrongPassword!1",
            "full_name": "Alice OrgA",
            "organization_name": "Org Alpha",
        },
    )
    assert r_a.status_code == 201
    tok_a = r_a.json()["access_token"]
    key_a = r_a.json()["initial_api_key"]
    assert key_a.startswith("riq_live_")

    # Org B
    r_b = client.post(
        "/api/v1/auth/register",
        json={
            "email": "bob@orgb.test",
            "password": "StrongPassword!2",
            "full_name": "Bob OrgB",
            "organization_name": "Org Beta",
        },
    )
    assert r_b.status_code == 201
    tok_b = r_b.json()["access_token"]

    # Ingest event into Org A via X-API-Key
    now = datetime.now(timezone.utc)
    ev_resp = client.post(
        "/api/v1/events",
        headers={"X-API-Key": key_a},
        json={
            "event_id": "evt_org_a_001",
            "distinct_id": "user_alpha_1",
            "event_name": "user_signed_up",
            "event_timestamp": now.isoformat(),
            "session_id": "sess_a_1",
            "page_or_feature": "/signup",
            "properties": {"plan": "pro", "country": "India", "acquisition_source": "organic_search"},
            "source": "web_sdk",
        },
    )
    assert ev_resp.status_code == 202
    assert ev_resp.json()["status"] == "accepted"

    # Org B MUST NOT see Org A's customer or events
    cust_b = client.get("/api/v1/analytics/customers", headers=_auth_header(tok_b))
    assert cust_b.status_code == 200
    assert cust_b.json()["count"] == 0

    sql_b = client.post(
        "/api/v1/sql-lab/execute",
        headers=_auth_header(tok_b),
        json={"query": "SELECT * FROM vw_customer_summary"},
    )
    assert sql_b.status_code == 200
    assert sql_b.json()["row_count"] == 0

    # Org A DOES see its own customer
    sql_a = client.post(
        "/api/v1/sql-lab/execute",
        headers=_auth_header(tok_a),
        json={"query": "SELECT external_id, current_plan FROM vw_customer_summary"},
    )
    assert sql_a.status_code == 200
    assert sql_a.json()["row_count"] == 1
    assert sql_a.json()["rows"][0]["external_id"] == "user_alpha_1"


def test_event_validation_and_deduplication(client: TestClient):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@retainiq.local", "password": "ChangeMeNow!123"},
    )
    tok = login.json()["access_token"]
    now = datetime.now(timezone.utc)

    # Invalid event name (injection attempt) rejected
    bad = client.post(
        "/api/v1/events",
        headers=_auth_header(tok),
        json={
            "event_id": "evt_bad_1",
            "distinct_id": "u1",
            "event_name": "drop;table",
            "event_timestamp": now.isoformat(),
        },
    )
    assert bad.status_code == 422

    # Valid event accepted
    payload = {
        "event_id": "evt_dedup_100",
        "distinct_id": "cust_live_100",
        "event_name": "feature_used",
        "event_timestamp": (now - timedelta(days=2)).isoformat(),
        "session_id": "sess_100",
        "page_or_feature": "workflow_builder",
        "properties": {"feature": "workflow_builder", "plan": "starter", "country": "India"},
        "source": "pulseflow_demo_saas",
    }
    first = client.post("/api/v1/events", headers=_auth_header(tok), json=payload)
    assert first.status_code == 202
    assert first.json()["status"] == "accepted"

    # Duplicate event safely deduplicated
    dup = client.post("/api/v1/events", headers=_auth_header(tok), json=payload)
    assert dup.status_code == 202
    assert dup.json()["status"] == "duplicate"

    # Inactivity event does NOT mark customer as verified churn
    inact = client.post(
        "/api/v1/events",
        headers=_auth_header(tok),
        json={
            "event_id": "evt_inact_100",
            "distinct_id": "cust_live_100",
            "event_name": "user_became_inactive",
            "event_timestamp": now.isoformat(),
            "session_id": "sess_101",
        },
    )
    assert inact.status_code == 202
    custs = client.get("/api/v1/analytics/customers?search=cust_live_100", headers=_auth_header(tok)).json()["customers"]
    assert len(custs) == 1
    assert custs[0]["status"] == "inactive"
    assert custs[0]["verified_churn"] is False


def test_stripe_webhook_signature_lifecycle_and_out_of_order(client: TestClient):
    now_ts = int(time.time())
    sub_created = {
        "id": "evt_stripe_create_1",
        "type": "customer.subscription.created",
        "created": now_ts - 200,
        "livemode": False,
        "data": {
            "object": {
                "id": "sub_test_001",
                "customer": "cus_test_001",
                "status": "active",
                "currency": "usd",
                "items": {
                    "data": [
                        {
                            "price": {
                                "unit_amount": 4900,
                                "currency": "usd",
                                "nickname": "starter",
                                "recurring": {"interval": "month"},
                            }
                        }
                    ]
                },
                "metadata": {"customer_id": "stripe_acct_001"},
            }
        },
    }
    raw_create = json.dumps(sub_created).encode("utf-8")

    # Invalid signature must be rejected
    bad_sig = client.post(
        "/api/v1/webhooks/stripe",
        content=raw_create,
        headers={"Stripe-Signature": "t=123,v1=deadbeef", "Content-Type": "application/json"},
    )
    assert bad_sig.status_code == 400

    # Valid signature succeeds and labels as test data
    ok_create = client.post(
        "/api/v1/webhooks/stripe",
        content=raw_create,
        headers={"Stripe-Signature": _sign_stripe(raw_create), "Content-Type": "application/json"},
    )
    assert ok_create.status_code == 200
    assert ok_create.json()["status"] == "processed"
    assert ok_create.json()["is_test_data"] is True

    # Duplicate delivery safely ignored
    dup = client.post(
        "/api/v1/webhooks/stripe",
        content=raw_create,
        headers={"Stripe-Signature": _sign_stripe(raw_create), "Content-Type": "application/json"},
    )
    assert dup.status_code == 200
    assert dup.json()["status"] == "duplicate"

    # Upgrade event
    sub_upgrade = {
        "id": "evt_stripe_upgrade_2",
        "type": "customer.subscription.updated",
        "created": now_ts - 100,
        "livemode": False,
        "data": {
            "object": {
                "id": "sub_test_001",
                "customer": "cus_test_001",
                "status": "active",
                "currency": "usd",
                "items": {
                    "data": [
                        {
                            "price": {
                                "unit_amount": 14900,
                                "currency": "usd",
                                "nickname": "pro",
                                "recurring": {"interval": "month"},
                            }
                        }
                    ]
                },
            }
        },
    }
    raw_upg = json.dumps(sub_upgrade).encode("utf-8")
    assert (
        client.post(
            "/api/v1/webhooks/stripe",
            content=raw_upg,
            headers={"Stripe-Signature": _sign_stripe(raw_upg), "Content-Type": "application/json"},
        ).status_code
        == 200
    )

    # Out-of-order older event ignored safely
    old_ev = {**sub_created, "id": "evt_stripe_old_3", "created": now_ts - 500}
    raw_old = json.dumps(old_ev).encode("utf-8")
    old_resp = client.post(
        "/api/v1/webhooks/stripe",
        content=raw_old,
        headers={"Stripe-Signature": _sign_stripe(raw_old), "Content-Type": "application/json"},
    )
    assert old_resp.status_code == 200
    assert old_resp.json()["status"] == "ignored_out_of_order"

    # Payment failure MUST NOT mark customer as verified_churn
    inv_fail = {
        "id": "evt_stripe_inv_fail_4",
        "type": "invoice.payment_failed",
        "created": now_ts - 50,
        "livemode": False,
        "data": {
            "object": {
                "id": "in_test_001",
                "customer": "cus_test_001",
                "subscription": "sub_test_001",
                "amount_due": 14900,
                "amount_paid": 0,
                "currency": "usd",
                "attempt_count": 1,
            }
        },
    }
    raw_fail = json.dumps(inv_fail).encode("utf-8")
    assert (
        client.post(
            "/api/v1/webhooks/stripe",
            content=raw_fail,
            headers={"Stripe-Signature": _sign_stripe(raw_fail), "Content-Type": "application/json"},
        ).status_code
        == 200
    )

    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@retainiq.local", "password": "ChangeMeNow!123"},
    ).json()["access_token"]
    subs = client.get("/api/v1/analytics/subscriptions", headers=_auth_header(tok)).json()
    assert subs["summary"]["upgrades"] >= 1
    assert subs["summary"]["failed_payments"] >= 1
    assert subs["summary"]["cancellations"] == 0
    assert subs["summary"]["test_mode_records"] >= 1

    # Now cancellation marks verified churn separately
    sub_cancel = {
        "id": "evt_stripe_cancel_5",
        "type": "customer.subscription.deleted",
        "created": now_ts - 10,
        "livemode": False,
        "data": {"object": {"id": "sub_test_001", "customer": "cus_test_001", "status": "canceled"}},
    }
    raw_cancel = json.dumps(sub_cancel).encode("utf-8")
    assert (
        client.post(
            "/api/v1/webhooks/stripe",
            content=raw_cancel,
            headers={"Stripe-Signature": _sign_stripe(raw_cancel), "Content-Type": "application/json"},
        ).status_code
        == 200
    )
    subs2 = client.get("/api/v1/analytics/subscriptions", headers=_auth_header(tok)).json()
    assert subs2["summary"]["cancellations"] == 1


def test_analytics_ml_recommendations_sql_guardrails_and_privacy(client: TestClient):
    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@retainiq.local", "password": "ChangeMeNow!123"},
    ).json()["access_token"]

    # Populate labeled demo data (strictly data_environment='demo')
    demo_res = client.post("/api/v1/admin/demo-data/populate", headers=_auth_header(tok))
    assert demo_res.status_code == 200
    assert demo_res.json()["data_environment"] == "demo"

    # Metrics & formulas
    ov = client.get("/api/v1/analytics/overview?data_env=demo", headers=_auth_header(tok))
    assert ov.status_code == 200
    body = ov.json()
    assert body["summary"]["total_customers"] >= 36
    assert "retention_rate" in body["formulas"]
    assert "clv" in body["formulas"]

    # Retention & cohort matrix
    ret = client.get("/api/v1/analytics/retention?data_env=demo", headers=_auth_header(tok))
    assert ret.status_code == 200
    assert len(ret.json()["cohort_matrix"]) >= 1
    assert len(ret.json()["daily_retention"]) >= 1

    # RFM segmentation
    seg = client.get("/api/v1/analytics/segmentation?data_env=demo", headers=_auth_header(tok))
    assert seg.status_code == 200
    assert seg.json()["total_segmented"] >= 36

    # Product usage funnel
    usage = client.get("/api/v1/analytics/product-usage?data_env=demo", headers=_auth_header(tok))
    assert usage.status_code == 200
    assert len(usage.json()["funnel"]) == 5

    # ML baseline model evaluation
    ml_ov = client.get("/api/v1/ml/overview?data_env=demo", headers=_auth_header(tok))
    assert ml_ov.status_code == 200
    ml_body = ml_ov.json()
    assert len(ml_body["models"]) >= 2
    assert ml_body["active_model"]["dataset_type"] == "historical"
    assert ml_body["models"][0]["evaluation"]["roc_auc"] > 0.65
    assert len(ml_body["predictions"]) >= 1
    assert "not verified future churn" in ml_body["predictions"][0]["disclaimer"].lower()

    # Retention recommendations approval workflow
    recs = client.get("/api/v1/recommendations?data_env=demo", headers=_auth_header(tok)).json()["recommendations"]
    assert len(recs) >= 1
    assert recs[0]["requires_human_approval"] is True
    rec_id = recs[0]["id"]
    upd = client.patch(
        f"/api/v1/recommendations/{rec_id}/status",
        headers=_auth_header(tok),
        json={"status": "Approved", "note": "Reviewed by CS lead"},
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "Approved"

    # SQL Lab safety guardrails
    safe = client.post(
        "/api/v1/sql-lab/execute",
        headers=_auth_header(tok),
        json={"query": "SELECT segment_name, customer_count FROM vw_segment_performance"},
    )
    assert safe.status_code == 200
    assert safe.json()["row_count"] >= 1

    # Destructive query blocked
    drop = client.post(
        "/api/v1/sql-lab/execute",
        headers=_auth_header(tok),
        json={"query": "DROP TABLE customers"},
    )
    assert drop.status_code == 400

    # Raw table access blocked (must use approved vw_* views)
    raw_tbl = client.post(
        "/api/v1/sql-lab/execute",
        headers=_auth_header(tok),
        json={"query": "SELECT * FROM users"},
    )
    assert raw_tbl.status_code == 400

    # Multi-statement blocked
    multi = client.post(
        "/api/v1/sql-lab/execute",
        headers=_auth_header(tok),
        json={"query": "SELECT * FROM vw_segment_performance; DELETE FROM customers"},
    )
    assert multi.status_code == 400

    # DPDP export & erasure
    cust_id = client.get("/api/v1/analytics/customers?data_env=demo", headers=_auth_header(tok)).json()["customers"][0]["id"]
    exp = client.get(f"/api/v1/privacy/customers/{cust_id}/export", headers=_auth_header(tok))
    assert exp.status_code == 200
    assert "customer" in exp.json()

    erased = client.delete(f"/api/v1/privacy/customers/{cust_id}/erase", headers=_auth_header(tok))
    assert erased.status_code == 200
    assert erased.json()["status"] == "anonymized"
