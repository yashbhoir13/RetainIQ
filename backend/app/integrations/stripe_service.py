"""Stripe webhook verification and idempotent, out-of-order-safe billing event processor."""
from __future__ import annotations

import hashlib
import hmac
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.events_bus import event_bus
from app.core.security import pseudonymize_id
from app.models import (
    Customer,
    CustomerProfile,
    DataSyncStatus,
    Invoice,
    PaymentEvent,
    ProviderConnection,
    Subscription,
    SubscriptionHistory,
    WebhookEvent,
)

PLAN_RANKS = {
    "free": 0,
    "starter": 1,
    "basic": 1,
    "pro": 2,
    "growth": 2,
    "business": 3,
    "enterprise": 4,
}


def verify_stripe_signature(
    payload: bytes,
    sig_header: str,
    webhook_secret: str,
    tolerance_seconds: int = 300,
) -> Tuple[bool, str]:
    """Verify Stripe's HMAC-SHA256 Stripe-Signature header."""
    if not webhook_secret:
        return False, "Stripe webhook signing secret is not configured"
    if not sig_header:
        return False, "Missing Stripe-Signature header"

    timestamp: Optional[str] = None
    signatures: list[str] = []
    for part in sig_header.split(","):
        if "=" not in part:
            continue
        k, v = part.strip().split("=", 1)
        if k == "t":
            timestamp = v
        elif k == "v1":
            signatures.append(v)

    if not timestamp or not signatures:
        return False, "Malformed Stripe-Signature header"

    try:
        ts_int = int(timestamp)
    except ValueError:
        return False, "Invalid timestamp in Stripe-Signature header"

    if tolerance_seconds > 0 and abs(int(time.time()) - ts_int) > tolerance_seconds:
        return False, "Stripe webhook timestamp outside tolerance window"

    signed_payload = f"{timestamp}.".encode("utf-8") + payload
    expected = hmac.new(
        webhook_secret.encode("utf-8"),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()

    if any(hmac.compare_digest(expected, sig) for sig in signatures):
        return True, "verified"
    return False, "Stripe signature mismatch"


def _epoch_to_dt(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc)
    except (ValueError, TypeError, OSError):
        return None


def _ensure_tz(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _extract_plan_info(sub_obj: Dict[str, Any]) -> Tuple[str, int, str, str, float]:
    items = (sub_obj.get("items") or {}).get("data") or []
    plan_name = "starter"
    amount_cents = 0
    currency = (sub_obj.get("currency") or "usd").upper()
    interval = "month"

    if items:
        item = items[0]
        price = item.get("price") or item.get("plan") or {}
        amount_cents = int(price.get("unit_amount") or price.get("amount") or 0)
        currency = (price.get("currency") or currency).upper()
        recurring = price.get("recurring") or {}
        interval = recurring.get("interval") or price.get("interval") or "month"
        plan_name = (
            price.get("nickname")
            or price.get("lookup_key")
            or (sub_obj.get("metadata") or {}).get("plan_name")
            or price.get("id")
            or "starter"
        )
    else:
        meta = sub_obj.get("metadata") or {}
        plan_name = meta.get("plan_name") or "starter"
        amount_cents = int(meta.get("amount_cents") or 0)

    normalized = plan_name.lower().strip().replace(" ", "_")
    # Monthly recurring revenue normalization
    raw_amount = amount_cents / 100.0
    mrr = raw_amount / 12.0 if interval == "year" else raw_amount
    return normalized, amount_cents, currency, interval, round(mrr, 2)


def _plan_rank(plan_name: str, mrr: float) -> int:
    for key, rank in PLAN_RANKS.items():
        if key in plan_name.lower():
            return rank
    if mrr >= 400:
        return 4
    if mrr >= 100:
        return 2
    if mrr > 0:
        return 1
    return 0


def _get_or_create_customer(
    db: Session,
    org_id: str,
    stripe_customer_id: Optional[str],
    external_ref: Optional[str],
    is_test: bool,
    event_ts: datetime,
) -> Customer:
    cust = None
    if stripe_customer_id:
        cust = db.execute(
            select(Customer).where(
                Customer.org_id == org_id, Customer.stripe_customer_id == stripe_customer_id
            )
        ).scalar_one_or_none()
    if not cust and external_ref:
        cust = db.execute(
            select(Customer).where(Customer.org_id == org_id, Customer.external_id == external_ref)
        ).scalar_one_or_none()
    if not cust:
        ext_id = external_ref or stripe_customer_id or f"stripe_anon_{int(time.time())}"
        cust = Customer(
            org_id=org_id,
            external_id=ext_id,
            pseudonymous_id=pseudonymize_id(ext_id, org_id),
            display_name=ext_id,
            stripe_customer_id=stripe_customer_id,
            status="active",
            first_seen_at=event_ts,
            last_seen_at=event_ts,
            acquisition_source="stripe_billing",
            data_environment="test" if is_test else "production",
            is_test_data=is_test,
        )
        db.add(cust)
        db.flush()
        db.add(CustomerProfile(org_id=org_id, customer_id=cust.id))
        db.flush()
    elif stripe_customer_id and not cust.stripe_customer_id:
        cust.stripe_customer_id = stripe_customer_id
    return cust


def process_stripe_webhook(
    db: Session,
    org_id: str,
    event: Dict[str, Any],
    signature_verified: bool,
) -> Dict[str, Any]:
    """Process a verified Stripe webhook event safely (idempotent + out-of-order aware)."""
    external_event_id = str(event.get("id") or "")
    event_type = str(event.get("type") or "")
    if not external_event_id or not event_type:
        raise ValueError("Stripe event payload missing 'id' or 'type'")

    livemode = bool(event.get("livemode", False))
    is_test = not livemode
    data_env = "test" if is_test else "production"
    provider_ts = _epoch_to_dt(event.get("created")) or datetime.now(timezone.utc)
    now = datetime.now(timezone.utc)

    # Deduplication check on webhook_events
    existing = db.execute(
        select(WebhookEvent).where(
            WebhookEvent.org_id == org_id,
            WebhookEvent.provider == "stripe",
            WebhookEvent.external_event_id == external_event_id,
        )
    ).scalar_one_or_none()
    if existing:
        sync = _get_sync_status(db, org_id, "stripe")
        sync.duplicate_records += 1
        db.commit()
        return {"status": "duplicate", "event_id": external_event_id, "event_type": event_type}

    obj: Dict[str, Any] = (event.get("data") or {}).get("object") or {}
    meta: Dict[str, Any] = obj.get("metadata") or {}
    webhook_row = WebhookEvent(
        org_id=org_id,
        provider="stripe",
        external_event_id=external_event_id,
        event_type=event_type,
        signature_verified=signature_verified,
        is_test_data=is_test,
        processing_status="processed",
        payload_json=event,
        provider_created_at=provider_ts,
        received_at=now,
    )
    db.add(webhook_row)
    db.flush()

    sync = _get_sync_status(db, org_id, "stripe")
    conn = db.execute(
        select(ProviderConnection).where(
            ProviderConnection.org_id == org_id, ProviderConnection.provider == "stripe"
        )
    ).scalar_one_or_none()

    try:
        if event_type in (
            "customer.subscription.created",
            "customer.subscription.updated",
            "customer.subscription.deleted",
        ):
            sub_ext_id = str(obj.get("id") or "")
            stripe_cust_id = obj.get("customer")
            ext_ref = meta.get("customer_id") or meta.get("distinct_id") or stripe_cust_id
            cust = _get_or_create_customer(db, org_id, stripe_cust_id, ext_ref, is_test, provider_ts)
            profile = db.execute(
                select(CustomerProfile).where(CustomerProfile.customer_id == cust.id)
            ).scalar_one_or_none()
            if not profile:
                profile = CustomerProfile(org_id=org_id, customer_id=cust.id)
                db.add(profile)
                db.flush()

            sub = db.execute(
                select(Subscription).where(
                    Subscription.org_id == org_id,
                    Subscription.external_subscription_id == sub_ext_id,
                )
            ).scalar_one_or_none()

            # Out-of-order protection
            if sub and sub.last_provider_event_at and _ensure_tz(provider_ts) < _ensure_tz(sub.last_provider_event_at):
                webhook_row.processing_status = "ignored_out_of_order"
                sync.records_ingested += 1
                sync.latest_event_received_at = now
                db.commit()
                return {
                    "status": "ignored_out_of_order",
                    "event_id": external_event_id,
                    "event_type": event_type,
                }

            plan_name, amount_cents, currency, interval, mrr = _extract_plan_info(obj)
            new_rank = _plan_rank(plan_name, mrr)
            new_status = str(obj.get("status") or ("canceled" if event_type.endswith("deleted") else "active"))
            if event_type == "customer.subscription.deleted":
                new_status = "canceled"

            if not sub:
                sub = Subscription(
                    org_id=org_id,
                    customer_id=cust.id,
                    external_subscription_id=sub_ext_id,
                    plan_name=plan_name,
                    plan_tier_rank=new_rank,
                    billing_interval=interval,
                    currency=currency,
                    amount_cents=amount_cents,
                    mrr_amount=0.0 if new_status == "canceled" else mrr,
                    status=new_status,
                    cancel_at_period_end=bool(obj.get("cancel_at_period_end", False)),
                    current_period_start=_epoch_to_dt(obj.get("current_period_start")),
                    current_period_end=_epoch_to_dt(obj.get("current_period_end")),
                    canceled_at=_epoch_to_dt(obj.get("canceled_at")) or (provider_ts if new_status == "canceled" else None),
                    last_provider_event_at=provider_ts,
                    is_test_data=is_test,
                    data_environment=data_env,
                )
                db.add(sub)
                db.flush()
                db.add(
                    SubscriptionHistory(
                        org_id=org_id,
                        subscription_id=sub.id,
                        customer_id=cust.id,
                        change_type="canceled" if new_status == "canceled" else "created",
                        previous_plan=None,
                        new_plan=plan_name,
                        previous_mrr=0.0,
                        new_mrr=sub.mrr_amount,
                        mrr_delta=sub.mrr_amount,
                        provider_event_id=external_event_id,
                        occurred_at=provider_ts,
                        is_test_data=is_test,
                    )
                )
            else:
                prev_plan = sub.plan_name
                prev_mrr = sub.mrr_amount
                prev_rank = sub.plan_tier_rank

                sub.plan_name = plan_name
                sub.plan_tier_rank = new_rank
                sub.billing_interval = interval
                sub.currency = currency
                sub.amount_cents = amount_cents
                sub.status = new_status
                sub.mrr_amount = 0.0 if new_status == "canceled" else mrr
                sub.cancel_at_period_end = bool(obj.get("cancel_at_period_end", False))
                sub.current_period_start = _epoch_to_dt(obj.get("current_period_start")) or sub.current_period_start
                sub.current_period_end = _epoch_to_dt(obj.get("current_period_end")) or sub.current_period_end
                sub.last_provider_event_at = provider_ts

                if new_status == "canceled":
                    sub.canceled_at = _epoch_to_dt(obj.get("canceled_at")) or provider_ts
                    cancel_details = obj.get("cancellation_details") or {}
                    sub.cancellation_reason = cancel_details.get("reason") or "cancellation_requested"
                    change_type = "canceled"
                elif new_rank > prev_rank or mrr > prev_mrr:
                    change_type = "upgraded"
                    profile.plan_change_count += 1
                elif new_rank < prev_rank or mrr < prev_mrr:
                    change_type = "downgraded"
                    profile.plan_change_count += 1
                else:
                    change_type = "status_changed"

                db.add(
                    SubscriptionHistory(
                        org_id=org_id,
                        subscription_id=sub.id,
                        customer_id=cust.id,
                        change_type=change_type,
                        previous_plan=prev_plan,
                        new_plan=plan_name,
                        previous_mrr=prev_mrr,
                        new_mrr=sub.mrr_amount,
                        mrr_delta=round(sub.mrr_amount - prev_mrr, 2),
                        provider_event_id=external_event_id,
                        occurred_at=provider_ts,
                        is_test_data=is_test,
                    )
                )

            # Update customer & profile — keep cancellations strictly separate from payment failures
            profile.current_plan = plan_name
            profile.mrr_amount = sub.mrr_amount
            if new_status == "canceled":
                cust.status = "churned"
                cust.verified_churn = True
                cust.churned_at = sub.canceled_at or provider_ts
                cust.churn_reason = sub.cancellation_reason or "subscription_canceled"
            elif new_status in ("past_due", "unpaid"):
                cust.status = "at_risk"
                # DO NOT mark verified_churn purely on a payment failure
            elif new_status in ("active", "trialing"):
                cust.status = "active"
                cust.verified_churn = False

        elif event_type in ("invoice.paid", "invoice.payment_failed"):
            inv_ext_id = str(obj.get("id") or "")
            stripe_cust_id = obj.get("customer")
            ext_ref = meta.get("customer_id") or stripe_cust_id
            cust = _get_or_create_customer(db, org_id, stripe_cust_id, ext_ref, is_test, provider_ts)
            profile = db.execute(
                select(CustomerProfile).where(CustomerProfile.customer_id == cust.id)
            ).scalar_one_or_none()
            if not profile:
                profile = CustomerProfile(org_id=org_id, customer_id=cust.id)
                db.add(profile)
                db.flush()

            sub = None
            if obj.get("subscription"):
                sub = db.execute(
                    select(Subscription).where(
                        Subscription.org_id == org_id,
                        Subscription.external_subscription_id == str(obj["subscription"]),
                    )
                ).scalar_one_or_none()

            is_paid = event_type == "invoice.paid"
            amount_due = int(obj.get("amount_due") or 0)
            amount_paid = int(obj.get("amount_paid") or (amount_due if is_paid else 0))
            currency = (obj.get("currency") or "usd").upper()

            inv = db.execute(
                select(Invoice).where(Invoice.org_id == org_id, Invoice.external_invoice_id == inv_ext_id)
            ).scalar_one_or_none()
            if not inv:
                inv = Invoice(
                    org_id=org_id,
                    customer_id=cust.id,
                    subscription_id=sub.id if sub else None,
                    external_invoice_id=inv_ext_id,
                    amount_due_cents=amount_due,
                    amount_paid_cents=amount_paid,
                    currency=currency,
                    status="paid" if is_paid else "failed",
                    attempt_count=int(obj.get("attempt_count") or 1),
                    issued_at=provider_ts,
                    paid_at=provider_ts if is_paid else None,
                    is_test_data=is_test,
                    data_environment=data_env,
                )
                db.add(inv)
                db.flush()
            else:
                inv.status = "paid" if is_paid else "failed"
                inv.amount_paid_cents = amount_paid
                inv.attempt_count = int(obj.get("attempt_count") or inv.attempt_count + 1)
                if is_paid:
                    inv.paid_at = provider_ts

            db.add(
                PaymentEvent(
                    org_id=org_id,
                    customer_id=cust.id,
                    invoice_id=inv.id,
                    provider="stripe",
                    event_type="payment_succeeded" if is_paid else "payment_failed",
                    amount_cents=amount_paid if is_paid else amount_due,
                    currency=currency,
                    failure_reason=None if is_paid else str(obj.get("billing_reason") or "payment_failed"),
                    provider_event_id=external_event_id,
                    occurred_at=provider_ts,
                    is_test_data=is_test,
                )
            )
            if is_paid:
                profile.lifetime_revenue = round(profile.lifetime_revenue + (amount_paid / 100.0), 2)
            else:
                profile.payment_failure_count += 1
                if cust.status != "churned":
                    cust.status = "at_risk"
                if sub:
                    db.add(
                        SubscriptionHistory(
                            org_id=org_id,
                            subscription_id=sub.id,
                            customer_id=cust.id,
                            change_type="payment_failed",
                            previous_plan=sub.plan_name,
                            new_plan=sub.plan_name,
                            previous_mrr=sub.mrr_amount,
                            new_mrr=sub.mrr_amount,
                            mrr_delta=0.0,
                            provider_event_id=external_event_id,
                            occurred_at=provider_ts,
                            is_test_data=is_test,
                        )
                    )

        elif event_type == "checkout.session.completed":
            stripe_cust_id = obj.get("customer")
            ext_ref = obj.get("client_reference_id") or meta.get("customer_id") or stripe_cust_id
            cust = _get_or_create_customer(db, org_id, stripe_cust_id, ext_ref, is_test, provider_ts)
            cust.last_seen_at = provider_ts
            cust.status = "active"
            amount_total = int(obj.get("amount_total") or 0)
            if amount_total > 0:
                db.add(
                    PaymentEvent(
                        org_id=org_id,
                        customer_id=cust.id,
                        provider="stripe",
                        event_type="checkout_completed",
                        amount_cents=amount_total,
                        currency=(obj.get("currency") or "usd").upper(),
                        provider_event_id=external_event_id,
                        occurred_at=provider_ts,
                        is_test_data=is_test,
                    )
                )

        sync.records_ingested += 1
        sync.last_successful_sync_at = now
        sync.latest_event_received_at = now
        sync.last_api_error = None

        if conn:
            conn.status = "connected"
            conn.is_enabled = True
            conn.is_test_mode = is_test
            conn.last_verified_at = now
            conn.last_error = None

        db.commit()

        event_bus.publish_sync(
            org_id,
            {
                "event_id": external_event_id,
                "event_name": f"stripe.{event_type}",
                "distinct_id": obj.get("customer") or "stripe",
                "source": "stripe_webhook",
                "event_timestamp": provider_ts.isoformat(),
                "processing_status": "processed",
                "is_test_data": is_test,
            },
        )
        return {"status": "processed", "event_id": external_event_id, "event_type": event_type, "is_test_data": is_test}
    except Exception as exc:
        webhook_row.processing_status = "failed"
        webhook_row.error_message = str(exc)[:500]
        sync.records_failed += 1
        sync.last_api_error = str(exc)[:500]
        if conn:
            conn.last_error = str(exc)[:500]
        db.commit()
        raise


def _get_sync_status(db: Session, org_id: str, provider: str) -> DataSyncStatus:
    sync = db.execute(
        select(DataSyncStatus).where(DataSyncStatus.org_id == org_id, DataSyncStatus.provider == provider)
    ).scalar_one_or_none()
    if not sync:
        sync = DataSyncStatus(org_id=org_id, provider=provider)
        db.add(sync)
        db.flush()
    return sync
