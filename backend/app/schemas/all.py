"""Pydantic v2 request and response schemas for RetainIQ."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _validate_email_simple(v: str) -> str:
    s = v.strip().lower()
    if "@" not in s or s.startswith("@") or s.endswith("@") or "." not in s.split("@", 1)[1]:
        raise ValueError("Invalid email address")
    if any(ch in s for ch in " \t\n\r;\"'<>"):
        raise ValueError("Email contains disallowed characters")
    return s


# --- Auth ---
class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=160)
    organization_name: str = Field(min_length=2, max_length=180)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _validate_email_simple(v)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _validate_email_simple(v)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    org_id: str
    email: str
    full_name: str
    role: str
    is_active: bool
    last_login_at: Optional[datetime] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
    organization_name: str
    initial_api_key: Optional[str] = None


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    key_prefix: str
    scopes: str
    is_active: bool
    last_used_at: Optional[datetime] = None
    created_at: datetime


# --- Event Ingestion ---
class EventIngestRequest(BaseModel):
    event_id: str = Field(min_length=3, max_length=160, description="Unique client-generated event ID for idempotency")
    distinct_id: Optional[str] = Field(default=None, min_length=1, max_length=180)
    customer_id: Optional[str] = Field(default=None, min_length=1, max_length=180)
    event_name: str = Field(min_length=2, max_length=120)
    event_timestamp: datetime
    session_id: Optional[str] = Field(default=None, max_length=140)
    page_or_feature: Optional[str] = Field(default=None, max_length=180)
    properties: Dict[str, Any] = Field(default_factory=dict)
    source: str = Field(default="web_sdk", min_length=2, max_length=80)
    data_environment: str = Field(default="production", max_length=32)
    is_test_data: bool = False

    @field_validator("event_name")
    @classmethod
    def sanitize_event_name(cls, v: str) -> str:
        cleaned = v.strip().lower().replace(" ", "_")
        if not cleaned or any(ch in cleaned for ch in ";\"'<>\n\r"):
            raise ValueError("event_name contains disallowed characters")
        return cleaned

    @field_validator("data_environment")
    @classmethod
    def validate_env(cls, v: str) -> str:
        allowed = {"production", "test", "demo", "historical"}
        if v not in allowed:
            raise ValueError(f"data_environment must be one of {sorted(allowed)}")
        return v

    @field_validator("distinct_id", "customer_id")
    @classmethod
    def strip_ids(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = v.strip()
        if any(ch in s for ch in ";\"'<>\n\r"):
            raise ValueError("identifier contains disallowed characters")
        return s

    @field_validator("properties")
    @classmethod
    def validate_properties_size(cls, v: Dict[str, Any]) -> Dict[str, Any]:
        if len(v) > 64:
            raise ValueError("properties dictionary exceeds maximum of 64 keys")
        return v


class EventBatchIngestRequest(BaseModel):
    events: List[EventIngestRequest] = Field(min_length=1, max_length=100)


class EventIngestResponse(BaseModel):
    event_id: str
    status: str  # accepted | duplicate
    customer_id: Optional[str] = None
    received_timestamp: datetime
    posthog_forwarded: bool = False


# --- Integrations ---
class ProviderConfigRequest(BaseModel):
    api_key: Optional[str] = None
    host: Optional[str] = None
    webhook_secret: Optional[str] = None
    access_token: Optional[str] = None
    base_url: Optional[str] = None
    is_test_mode: bool = True
    is_enabled: bool = True


# --- Retention Recommendations ---
class RecommendationStatusUpdate(BaseModel):
    status: str  # Approved | Completed | Dismissed | Pending
    note: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        allowed = {"Pending", "Approved", "Completed", "Dismissed"}
        if v not in allowed:
            raise ValueError(f"Status must be one of {sorted(allowed)}")
        return v


# --- SQL Analytics Lab ---
class SqlQueryRequest(BaseModel):
    query: str = Field(min_length=5, max_length=4000)
    limit: int = Field(default=200, ge=1, le=1000)


# --- Privacy / DPDP ---
class ConsentUpdateRequest(BaseModel):
    distinct_id: str = Field(min_length=1, max_length=180)
    purpose: str = Field(default="product_analytics", max_length=80)
    granted: bool
    policy_version: str = Field(default="v1.0-DPDP", max_length=32)


class RetentionPolicyRequest(BaseModel):
    data_retention_days: int = Field(ge=30, le=3650)
