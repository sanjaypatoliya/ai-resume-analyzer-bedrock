import threading
import time
from collections.abc import Callable

import httpx
import structlog

logger = structlog.get_logger(__name__)

JWKS_CACHE_SECONDS = 3600
JWKS_TIMEOUT_SECONDS = 5.0


class JwksError(Exception):
    """The signing keys could not be fetched or the key id is unknown."""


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
                raise JwksError("Unknown signing key id")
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
