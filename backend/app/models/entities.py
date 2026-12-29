"""SQLAlchemy 2.0 ORM models for RetainIQ (PostgreSQL 16 + SQLite compatible)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


# 1. organizations
class Organization(Base, TimestampMixin):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    plan_tier: Mapped[str] = mapped_column(String(50), default="growth", nullable=False)
    data_retention_days: Mapped[int] = mapped_column(Integer, default=365, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    users: Mapped[List["User"]] = relationship(back_populates="organization", cascade="all, delete-orphan")


# 2. users
class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="analyst", nullable=False)  # admin | analyst | viewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    organization: Mapped["Organization"] = relationship(back_populates="users")


# API keys for ingestion endpoint authentication
class ApiKey(Base, TimestampMixin):
    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(40), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    scopes: Mapped[str] = mapped_column(String(120), default="events:write", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


# 3. customers
class Customer(Base, TimestampMixin):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("org_id", "external_id", name="uq_customers_org_external_id"),
        Index("ix_customers_org_status", "org_id", "status"),
        Index("ix_customers_org_env", "org_id", "data_environment"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    external_id: Mapped[str] = mapped_column(String(180), index=True, nullable=False)
    pseudonymous_id: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    email_masked: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    company_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(
        String(40), default="active", nullable=False
    )  # active | new | inactive | at_risk | churned | anonymized
    verified_churn: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    churned_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    churn_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    acquisition_source: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    country: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    region: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    stripe_customer_id: Mapped[Optional[str]] = mapped_column(String(120), index=True, nullable=True)
    hubspot_contact_id: Mapped[Optional[str]] = mapped_column(String(120), index=True, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    consent_analytics: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_environment: Mapped[str] = mapped_column(
        String(32), default="production", nullable=False
    )  # production | test | demo | historical
    is_test_data: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    profile: Mapped[Optional["CustomerProfile"]] = relationship(
        back_populates="customer", uselist=False, cascade="all, delete-orphan"
    )


# 4. customer_profiles
class CustomerProfile(Base, TimestampMixin):
    __tablename__ = "customer_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    current_plan: Mapped[str] = mapped_column(String(80), default="free", nullable=False)
    mrr_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    lifetime_revenue: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_events: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_sessions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_logins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    distinct_features_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    payment_failure_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    support_ticket_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    plan_change_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    days_since_last_activity: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    tenure_days: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    rfm_segment: Mapped[str] = mapped_column(String(80), default="New customers", nullable=False)
    rfm_score: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    customer: Mapped["Customer"] = relationship(back_populates="profile")


# 5. customer_events
class CustomerEvent(Base):
    __tablename__ = "customer_events"
    __table_args__ = (
        UniqueConstraint("org_id", "event_id", name="uq_customer_events_org_event_id"),
        Index("ix_events_org_timestamp", "org_id", "event_timestamp"),
        Index("ix_events_org_name_ts", "org_id", "event_name", "event_timestamp"),
        Index("ix_events_customer_ts", "customer_id", "event_timestamp"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    event_id: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    customer_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="SET NULL"), index=True, nullable=True
    )
    distinct_id: Mapped[str] = mapped_column(String(180), index=True, nullable=False)
    event_name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    received_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    session_id: Mapped[Optional[str]] = mapped_column(String(140), index=True, nullable=True)
    page_or_feature: Mapped[Optional[str]] = mapped_column(String(180), nullable=True)
    properties: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    source: Mapped[str] = mapped_column(String(80), default="web_sdk", nullable=False)
    processing_status: Mapped[str] = mapped_column(String(32), default="processed", nullable=False)
    data_environment: Mapped[str] = mapped_column(String(32), default="production", nullable=False)
    is_test_data: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


# 6. sessions
class CustomerSession(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        UniqueConstraint("org_id", "session_id", name="uq_sessions_org_session_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    session_id: Mapped[str] = mapped_column(String(140), index=True, nullable=False)
    customer_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="SET NULL"), index=True, nullable=True
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    event_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    entry_page: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    exit_page: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    source: Mapped[str] = mapped_column(String(80), default="web_sdk", nullable=False)
    data_environment: Mapped[str] = mapped_column(String(32), default="production", nullable=False)


# 7. features
class Feature(Base, TimestampMixin):
    __tablename__ = "features"
    __table_args__ = (
        UniqueConstraint("org_id", "key", name="uq_features_org_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="core", nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_core: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


# 8. feature_usage
class FeatureUsage(Base):
    __tablename__ = "feature_usage"
    __table_args__ = (
        Index("ix_feature_usage_org_feature", "org_id", "feature_key"),
        Index("ix_feature_usage_customer_feature", "customer_id", "feature_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    feature_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("features.id", ondelete="SET NULL"), nullable=True
    )
    feature_key: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    usage_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    first_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    data_environment: Mapped[str] = mapped_column(String(32), default="production", nullable=False)


# 9. subscriptions
class Subscription(Base, TimestampMixin):
    __tablename__ = "subscriptions"
    __table_args__ = (
        UniqueConstraint("org_id", "external_subscription_id", name="uq_sub_org_external"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    external_subscription_id: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    plan_name: Mapped[str] = mapped_column(String(80), nullable=False)
    plan_tier_rank: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    billing_interval: Mapped[str] = mapped_column(String(32), default="month", nullable=False)
    currency: Mapped[str] = mapped_column(String(12), default="USD", nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mrr_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(40), default="active", nullable=False
    )  # active | trialing | past_due | unpaid | canceled | incomplete
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cancellation_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    current_period_start: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    current_period_end: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    canceled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_provider_event_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_test_data: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_environment: Mapped[str] = mapped_column(String(32), default="test", nullable=False)


# 10. subscription_history
class SubscriptionHistory(Base):
    __tablename__ = "subscription_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    subscription_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("subscriptions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    change_type: Mapped[str] = mapped_column(
        String(60), nullable=False
    )  # created | upgraded | downgraded | renewed | canceled | payment_failed | status_changed
    previous_plan: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    new_plan: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    previous_mrr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    new_mrr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    mrr_delta: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    provider_event_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    is_test_data: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


# 11. invoices
class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("org_id", "external_invoice_id", name="uq_invoice_org_external"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    subscription_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("subscriptions.id", ondelete="SET NULL"), nullable=True
    )
    external_invoice_id: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    amount_due_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    amount_paid_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(12), default="USD", nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)  # paid | open | failed | void | uncollectible
    attempt_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_test_data: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_environment: Mapped[str] = mapped_column(String(32), default="test", nullable=False)


# 12. payment_events
class PaymentEvent(Base):
    __tablename__ = "payment_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="SET NULL"), index=True, nullable=True
    )
    invoice_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True
    )
    provider: Mapped[str] = mapped_column(String(40), default="stripe", nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)  # payment_succeeded | payment_failed | refund
    amount_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(12), default="USD", nullable=False)
    failure_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    provider_event_id: Mapped[Optional[str]] = mapped_column(String(160), index=True, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    is_test_data: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


# 13. support_interactions
class SupportInteraction(Base):
    __tablename__ = "support_interactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    channel: Mapped[str] = mapped_column(String(50), default="help_center", nullable=False)
    subject: Mapped[str] = mapped_column(String(240), nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="general", nullable=False)
    sentiment: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="open", nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    data_environment: Mapped[str] = mapped_column(String(32), default="production", nullable=False)


# 14. customer_segments
class CustomerSegment(Base):
    __tablename__ = "customer_segments"
    __table_args__ = (
        UniqueConstraint("org_id", "customer_id", name="uq_segment_org_customer"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    segment_name: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    recency_days: Mapped[float] = mapped_column(Float, nullable=False)
    frequency_count: Mapped[int] = mapped_column(Integer, nullable=False)
    monetary_value: Mapped[float] = mapped_column(Float, nullable=False)
    r_score: Mapped[int] = mapped_column(Integer, nullable=False)
    f_score: Mapped[int] = mapped_column(Integer, nullable=False)
    m_score: Mapped[int] = mapped_column(Integer, nullable=False)
    rfm_code: Mapped[str] = mapped_column(String(12), nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    data_environment: Mapped[str] = mapped_column(String(32), default="production", nullable=False)


# 15. model_versions
class ModelVersion(Base):
    __tablename__ = "model_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=True
    )
    version_tag: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    algorithm: Mapped[str] = mapped_column(String(80), nullable=False)
    dataset_source: Mapped[str] = mapped_column(String(120), nullable=False)  # historical_telco_benchmark | production
    dataset_type: Mapped[str] = mapped_column(String(40), default="historical", nullable=False)
    artifact_path: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    feature_names: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    feature_importance: Mapped[Dict[str, float]] = mapped_column(JSON, default=dict, nullable=False)
    hyperparameters: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    training_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    validation_strategy: Mapped[str] = mapped_column(String(160), default="stratified_holdout", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


# 16. model_evaluations
class ModelEvaluation(Base):
    __tablename__ = "model_evaluations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    model_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("model_versions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    algorithm: Mapped[str] = mapped_column(String(80), nullable=False)
    precision_score: Mapped[float] = mapped_column(Float, nullable=False)
    recall_score: Mapped[float] = mapped_column(Float, nullable=False)
    f1_score: Mapped[float] = mapped_column(Float, nullable=False)
    roc_auc: Mapped[float] = mapped_column(Float, nullable=False)
    pr_auc: Mapped[float] = mapped_column(Float, nullable=False)
    confusion_matrix_json: Mapped[List[List[int]]] = mapped_column(JSON, default=list, nullable=False)
    roc_curve_json: Mapped[List[Dict[str, float]]] = mapped_column(JSON, default=list, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


# 17. churn_predictions
class ChurnPrediction(Base):
    __tablename__ = "churn_predictions"
    __table_args__ = (
        Index("ix_churn_pred_org_customer", "org_id", "customer_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    model_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=False
    )
    model_version_tag: Mapped[str] = mapped_column(String(80), nullable=False)
    churn_probability: Mapped[float] = mapped_column(Float, nullable=False)
    risk_category: Mapped[str] = mapped_column(String(20), nullable=False)  # Low | Medium | High
    contributing_features: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    data_completeness: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    disclaimer: Mapped[str] = mapped_column(
        String(300),
        default="Model-estimated churn risk probability based on historical patterns; not verified future churn.",
        nullable=False,
    )
    predicted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    data_environment: Mapped[str] = mapped_column(String(32), default="production", nullable=False)


# 18. retention_recommendations
class RetentionRecommendation(Base, TimestampMixin):
    __tablename__ = "retention_recommendations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    rule_key: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    customer_segment: Mapped[str] = mapped_column(String(80), nullable=False)
    priority: Mapped[str] = mapped_column(String(20), default="Medium", nullable=False)  # Low | Medium | High | Critical
    status: Mapped[str] = mapped_column(
        String(24), default="Pending", nullable=False
    )  # Pending | Approved | Completed | Dismissed
    requires_human_approval: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_environment: Mapped[str] = mapped_column(String(32), default="production", nullable=False)

    actions: Mapped[List["RecommendationAction"]] = relationship(
        back_populates="recommendation", cascade="all, delete-orphan"
    )


# 19. recommendation_actions
class RecommendationAction(Base):
    __tablename__ = "recommendation_actions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    recommendation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("retention_recommendations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    previous_status: Mapped[str] = mapped_column(String(24), nullable=False)
    new_status: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    acted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    recommendation: Mapped["RetentionRecommendation"] = relationship(back_populates="actions")


# 20. provider_connections
class ProviderConnection(Base, TimestampMixin):
    __tablename__ = "provider_connections"
    __table_args__ = (
        UniqueConstraint("org_id", "provider", name="uq_provider_org"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    provider: Mapped[str] = mapped_column(String(60), nullable=False)  # retainiq_sdk | posthog | stripe | hubspot
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="not_configured", nullable=False
    )  # connected | not_configured | error | awaiting_events | disconnected
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_test_mode: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    encrypted_config: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    config_public: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


# 21. webhook_events
class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    __table_args__ = (
        UniqueConstraint("org_id", "provider", "external_event_id", name="uq_webhook_org_provider_event"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    external_event_id: Mapped[str] = mapped_column(String(160), index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    signature_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_test_data: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    processing_status: Mapped[str] = mapped_column(
        String(32), default="processed", nullable=False
    )  # processed | duplicate | ignored_out_of_order | failed
    payload_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    provider_created_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


# 22. ingestion_logs
class IngestionLog(Base):
    __tablename__ = "ingestion_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    source: Mapped[str] = mapped_column(String(80), nullable=False)
    event_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    event_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # accepted | duplicate | rejected | error
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


# 23. data_sync_status
class DataSyncStatus(Base, TimestampMixin):
    __tablename__ = "data_sync_status"
    __table_args__ = (
        UniqueConstraint("org_id", "provider", name="uq_sync_status_org_provider"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    provider: Mapped[str] = mapped_column(String(60), nullable=False)
    last_successful_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    latest_event_received_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    records_ingested: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    records_failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_records: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_api_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


# 24. audit_logs
class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    details: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


# DPDP Consent Records
class ConsentRecord(Base):
    __tablename__ = "consent_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    customer_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="SET NULL"), index=True, nullable=True
    )
    distinct_id: Mapped[str] = mapped_column(String(180), index=True, nullable=False)
    purpose: Mapped[str] = mapped_column(String(80), default="product_analytics", nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(32), default="v1.0-DPDP", nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
