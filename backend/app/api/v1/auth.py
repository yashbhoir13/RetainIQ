"""Authentication and ingestion API key routes."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_roles
from app.core.security import create_access_token, generate_api_key, hash_password, verify_password
from app.database.seed import ensure_org_defaults
from app.database.session import get_db
from app.models import ApiKey, Organization, User
from app.schemas.all import (
    ApiKeyCreateRequest,
    ApiKeyOut,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.services.audit import record_audit_log

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email_norm = payload.email.lower().strip()
    if db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Email address is already registered")

    slug_base = re.sub(r"[^a-z0-9]+", "-", payload.organization_name.lower()).strip("-") or "org"
    slug = slug_base
    suffix = 1
    while db.execute(select(Organization).where(Organization.slug == slug)).scalar_one_or_none():
        suffix += 1
        slug = f"{slug_base}-{suffix}"

    org = Organization(name=payload.organization_name.strip(), slug=slug)
    db.add(org)
    db.flush()

    initial_key = ensure_org_defaults(db, org)

    user = User(
        org_id=org.id,
        email=email_norm,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role="admin",
        is_active=True,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.flush()

    record_audit_log(
        db,
        org_id=org.id,
        user_id=user.id,
        action="auth.register",
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    token = create_access_token({"sub": user.id, "org_id": org.id, "role": user.role})
    return TokenResponse(
        access_token=token,
        user=UserOut.model_validate(user),
        organization_name=org.name,
        initial_api_key=initial_key,
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email_norm = payload.email.lower().strip()
    user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")

    user.last_login_at = datetime.now(timezone.utc)
    org = db.get(Organization, user.org_id)
    record_audit_log(
        db,
        org_id=user.org_id,
        user_id=user.id,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    token = create_access_token({"sub": user.id, "org_id": user.org_id, "role": user.role})
    return TokenResponse(
        access_token=token,
        user=UserOut.model_validate(user),
        organization_name=org.name if org else "RetainIQ",
    )


@router.get("/me", response_model=dict)
def me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    org = db.get(Organization, current_user.org_id)
    return {
        "user": UserOut.model_validate(current_user).model_dump(),
        "organization": {
            "id": org.id if org else current_user.org_id,
            "name": org.name if org else "RetainIQ",
            "slug": org.slug if org else "",
            "data_retention_days": org.data_retention_days if org else 365,
        },
    }


@router.get("/api-keys", response_model=list[ApiKeyOut])
def list_api_keys(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    keys = db.execute(
        select(ApiKey).where(ApiKey.org_id == current_user.org_id).order_by(ApiKey.created_at.desc())
    ).scalars().all()
    return [ApiKeyOut.model_validate(k) for k in keys]


@router.post("/api-keys", status_code=201)
def create_api_key(
    payload: ApiKeyCreateRequest,
    current_user: User = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    plaintext, prefix, key_hash = generate_api_key()
    row = ApiKey(
        org_id=current_user.org_id,
        name=payload.name.strip(),
        key_prefix=prefix,
        key_hash=key_hash,
        scopes="events:write",
    )
    db.add(row)
    record_audit_log(
        db,
        org_id=current_user.org_id,
        user_id=current_user.id,
        action="api_key.created",
        resource_type="api_key",
        resource_id=row.id,
        details={"name": row.name, "prefix": prefix},
    )
    db.commit()
    return {
        "id": row.id,
        "name": row.name,
        "key_prefix": prefix,
        "plaintext_key": plaintext,
        "warning": "Store this key securely. It will not be shown again.",
    }


@router.delete("/api-keys/{key_id}")
def revoke_api_key(
    key_id: str,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    key = db.execute(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.org_id == current_user.org_id)
    ).scalar_one_or_none()
    if not key:
        raise HTTPException(status_code=404, detail="API key not found")
    key.is_active = False
    record_audit_log(
        db,
        org_id=current_user.org_id,
        user_id=current_user.id,
        action="api_key.revoked",
        resource_type="api_key",
        resource_id=key.id,
    )
    db.commit()
    return {"status": "revoked", "id": key.id}
