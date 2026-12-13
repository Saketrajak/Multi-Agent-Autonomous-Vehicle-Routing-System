"""JWT Authentication and Role-Based Access Control (RBAC)."""

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Callable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.config import get_settings


class Role(str, Enum):
    ADMIN = "admin"
    OPERATOR = "operator"
    VIEWER = "viewer"


class UserClaims(BaseModel):
    sub: str
    role: Role
    exp: int


# Demo users for local/academic verification (passwords hashed or constant-time checked in prod)
_DEMO_USERS: dict[str, tuple[str, Role]] = {
    "saket_admin": ("admin@sih26037", Role.ADMIN),
    "fleet_operator": ("operator@sih26037", Role.OPERATOR),
    "observer": ("viewer@sih26037", Role.VIEWER),
}

bearer_scheme = HTTPBearer(auto_error=False)


def authenticate_user(username: str, password: str) -> UserClaims | None:
    """Validate credentials and return UserClaims if valid."""
    record = _DEMO_USERS.get(username)
    if not record or record[0] != password:
        return None
    settings = get_settings()
    exp = int((datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)).timestamp())
    return UserClaims(sub=username, role=record[1], exp=exp)


def create_access_token(claims: UserClaims) -> str:
    """Sign a JWT access token."""
    settings = get_settings()
    return jwt.encode(claims.model_dump(), settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> UserClaims:
    """Decode and verify a JWT access token."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        return UserClaims(**payload)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired authentication token: {exc}",
        ) from exc


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> UserClaims:
    """FastAPI dependency that extracts and verifies the Bearer JWT."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer token. Authenticate via POST /api/auth/login.",
        )
    return decode_access_token(credentials.credentials)


def require_role(*allowed_roles: Role) -> Callable[[UserClaims], UserClaims]:
    """FastAPI dependency factory enforcing RBAC."""
    def _checker(user: UserClaims = Depends(get_current_user)) -> UserClaims:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role.value}' lacks permission. Required: {[r.value for r in allowed_roles]}",
            )
        return user

    return _checker
