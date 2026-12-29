"""FastAPI dependencies for authentication, authorization, and org isolation."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, Header, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import decode_access_token, hash_api_key
from app.database.session import get_db
from app.models import ApiKey, Organization, User

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    token_param: Optional[str] = Query(default=None, alias="token"),
    db: Session = Depends(get_db),
) -> User:
    raw_token = credentials.credentials if credentials else token_param
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(raw_token)
    if not payload or "sub" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = db.get(User, payload["sub"])
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive",
        )
    return user


def require_roles(*allowed_roles: str):
    def _checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Required role: {', '.join(allowed_roles)}",
            )
        return current_user

    return _checker


def get_ingestion_org(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> tuple[Organization, Optional[User], str]:
    """Authenticate event ingestion via X-API-Key (SDK/server) OR Bearer JWT (logged-in UI/demo)."""
    if x_api_key:
        key_hash = hash_api_key(x_api_key.strip())
        api_key = db.execute(
            select(ApiKey).where(ApiKey.key_hash == key_hash, ApiKey.is_active.is_(True))
        ).scalar_one_or_none()
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or revoked ingestion API key",
            )
        org = db.get(Organization, api_key.org_id)
        if not org or not org.is_active:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization inactive")
        api_key.last_used_at = datetime.now(timezone.utc)
        db.commit()
        return org, None, "api_key"

    if credentials and credentials.credentials:
        payload = decode_access_token(credentials.credentials)
        if payload and "sub" in payload:
            user = db.get(User, payload["sub"])
            if user and user.is_active:
                org = db.get(Organization, user.org_id)
                if org and org.is_active:
                    return org, user, "jwt"

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Provide a valid X-API-Key header or Bearer JWT token",
    )
