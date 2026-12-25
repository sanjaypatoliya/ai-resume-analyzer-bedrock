import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx
import jwt
import structlog

logger = structlog.get_logger(__name__)

JWKS_CACHE_SECONDS = 3600
JWKS_TIMEOUT_SECONDS = 5.0


class JwksError(Exception):
    """The signing keys could not be fetched or the key id is unknown."""


class UnknownKeyError(JwksError):
    """The pool has no signing key with this key id (a bad or forged token)."""


class AuthError(Exception):
    """The token is missing, malformed, expired, or not meant for this app."""


@dataclass(frozen=True)
class CurrentUser:
    sub: str
    groups: tuple[str, ...]


def jwks_url(region: str, user_pool_id: str) -> str:
    return f"https://cognito-idp.{region}.amazonaws.com/{user_pool_id}/.well-known/jwks.json"


class JwksCache:
    """Fetches the user pool's public signing keys (JWKS) and keeps them for a while.

    An unknown key id triggers one refresh, because Cognito can rotate keys.
    A failed fetch never leaves a half-filled cache.
    """

    def __init__(
        self,
        url: str,
        ttl_seconds: int = JWKS_CACHE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._url = url
        self._ttl = ttl_seconds
        self._clock = clock
        self._keys: dict[str, dict] = {}
        self._fetched_at: float | None = None
        self._lock = threading.Lock()

    def get_key(self, kid: str) -> dict:
        with self._lock:
            if self._is_stale():
                self._refresh()
            key = self._keys.get(kid)
            if key is None:
                # Unknown key id: the pool may have rotated its keys, so refresh once.
                self._refresh()
                key = self._keys.get(kid)
            if key is None:
                raise UnknownKeyError("Unknown signing key id")
            return key

    def _is_stale(self) -> bool:
        return self._fetched_at is None or self._clock() - self._fetched_at >= self._ttl

    def _refresh(self) -> None:
        try:
            response = httpx.get(self._url, timeout=JWKS_TIMEOUT_SECONDS)
            response.raise_for_status()
            keys = {k["kid"]: k for k in response.json()["keys"]}
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            logger.warning("jwks_fetch_failed", error=type(exc).__name__)
            raise JwksError("Could not fetch signing keys") from exc
        self._keys = keys
        self._fetched_at = self._clock()
        logger.info("jwks_refreshed", key_count=len(keys))


def issuer_url(region: str, user_pool_id: str) -> str:
    return f"https://cognito-idp.{region}.amazonaws.com/{user_pool_id}"


def verify_token(token: str, *, keys: JwksCache, issuer: str, client_id: str) -> CurrentUser:
    """Check a Cognito access token and return who it belongs to.

    Checks the signature (RS256 only), issuer, expiry, token_use ("access") and
    the app client id. Raises AuthError for any failure. JwksError (keys could
    not be fetched) is not turned into AuthError: that is a server problem.
    """
    try:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if header.get("alg") != "RS256" or not isinstance(kid, str):
            raise AuthError("Unsupported token header")
        signing_key = jwt.PyJWK(keys.get_key(kid)).key
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            issuer=issuer,
            options={"require": ["exp", "iss", "sub"], "verify_aud": False},
        )
    except jwt.PyJWTError as exc:
        raise AuthError("Invalid token") from exc
    except UnknownKeyError as exc:
        raise AuthError("Invalid token") from exc

    if claims.get("token_use") != "access":
        raise AuthError("Not an access token")
    if claims.get("client_id") != client_id:
        raise AuthError("Token was issued for another app client")

    groups = claims.get("cognito:groups") or []
    if not isinstance(groups, list) or not all(isinstance(g, str) for g in groups):
        raise AuthError("Invalid groups claim")
    return CurrentUser(sub=claims["sub"], groups=tuple(groups))
