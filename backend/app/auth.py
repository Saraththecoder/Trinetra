"""Supabase JWT verification and role-based access control."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import jwt
from fastapi import Depends, Request
from jwt import PyJWKClient

from .config import Settings
from .errors import AppError

VALID_ROLES = frozenset({"guide", "auditor"})


@dataclass(frozen=True)
class AuthUser:
    user_id: str
    email: Optional[str]
    role: str
    site_id: Optional[str] = None


def decode_supabase_jwt(token: str, settings: Settings) -> dict:
    """Verify Supabase access token using HS256 secret or JWKS endpoint."""
    if not token:
        raise AppError(401, "UNAUTHORIZED", "Missing bearer token.")

    try:
        header = jwt.get_unverified_header(token)
        alg = header.get("alg", "")
        if alg == "HS256":
            if not settings.supabase_jwt_secret:
                raise AppError(503, "AUTH_NOT_CONFIGURED", "SUPABASE_JWT_SECRET is not configured.")
            return jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience="authenticated",
            )
        if alg in {"RS256", "ES256"}:
            if not settings.supabase_url:
                raise AppError(503, "AUTH_NOT_CONFIGURED", "SUPABASE_URL is not configured for JWKS.")
            jwk_client = PyJWKClient(f"{settings.supabase_url}/auth/v1/.well-known/jwks.json")
            signing_key = jwk_client.get_signing_key_from_jwt(token)
            return jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                audience="authenticated",
            )
        raise AppError(401, "INVALID_TOKEN", f"Unsupported JWT algorithm: {alg or 'none'}.")
    except AppError:
        raise
    except jwt.PyJWTError as exc:
        raise AppError(401, "INVALID_TOKEN", f"Invalid or expired token: {exc}") from exc


def get_current_user(request: Request) -> AuthUser:
    """Authenticate request and attach user's role from repository."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise AppError(401, "UNAUTHORIZED", "Authorization header with Bearer token is required.")

    token = auth_header[len("Bearer "):].strip()
    settings: Settings = request.app.state.settings
    claims = decode_supabase_jwt(token, settings)

    user_id = str(claims.get("sub") or "").strip()
    if not user_id:
        raise AppError(401, "INVALID_TOKEN", "Token is missing subject claim.")

    repo = request.app.state.repository
    role_info = repo.get_user_role(user_id)
    if role_info is None or role_info.get("role") not in VALID_ROLES:
        raise AppError(403, "ROLE_REQUIRED", "User has no assigned guide or auditor role.")

    user = AuthUser(
        user_id=user_id,
        email=claims.get("email"),
        role=role_info["role"],
        site_id=role_info.get("site_id"),
    )
    request.state.user_id = user.user_id
    return user


def require_auditor(user: AuthUser = Depends(get_current_user)) -> AuthUser:
    if user.role != "auditor":
        raise AppError(403, "FORBIDDEN", "Only auditors may perform this action.")
    return user
