from collections.abc import Callable

import structlog
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings
from app.services.auth_service import (
    AuthError,
    CurrentUser,
    JwksCache,
    JwksError,
    issuer_url,
    jwks_url,
    verify_token,
)

logger = structlog.get_logger(__name__)

ADMIN = "admin"
RECRUITER = "recruiter"

# auto_error=False so a missing header gives our 401, not FastAPI's 403.
_bearer = HTTPBearer(auto_error=False)

# One key cache per pool, shared by all requests.
_key_caches: dict[str, JwksCache] = {}


def _get_key_cache(url: str) -> JwksCache:
    cache = _key_caches.get(url)
    if cache is None:
        cache = _key_caches[url] = JwksCache(url)
    return cache


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> CurrentUser:
    settings = get_settings()
    if not settings.cognito_user_pool_id or not settings.cognito_client_id:
        # Login is not configured: refuse everything rather than let requests through.
        logger.warning("auth_not_configured")
        raise _unauthorized()
    if credentials is None:
        raise _unauthorized()

    region = settings.cognito_region
    pool_id = settings.cognito_user_pool_id
    try:
        return verify_token(
            credentials.credentials,
            keys=_get_key_cache(jwks_url(region, pool_id)),
            issuer=issuer_url(region, pool_id),
            client_id=settings.cognito_client_id,
        )
    except AuthError:
        raise _unauthorized("Invalid or expired token") from None
    except JwksError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sign-in service unavailable",
        ) from None


def require_role(*roles: str) -> Callable[..., CurrentUser]:
    """Dependency: the caller must be signed in and in at least one of `roles`.

    A user in no group is refused (403).
    """
    if not roles:
        raise ValueError("require_role needs at least one role")

    def dependency(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not set(roles) & set(user.groups):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed")
        return user

    return dependency
