import httpx
import pytest

from app.services import auth_service
from app.services.auth_service import JwksCache, JwksError


URL = "https://example.test/jwks.json"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def served(monkeypatch):
    """Stand-in for httpx.get. Set served.keys to change what the pool returns."""

    class Served:
        keys = [{"kid": "k1", "kty": "RSA"}]
        calls = 0
        fail = False

    state = Served()

    def fake_get(url, timeout):
        state.calls += 1
        assert url == URL
        if state.fail:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json={"keys": state.keys}, request=httpx.Request("GET", url))

    monkeypatch.setattr(auth_service.httpx, "get", fake_get)
    return state


def test_jwks_url():
    assert auth_service.jwks_url("us-east-1", "us-east-1_abc") == (
        "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_abc/.well-known/jwks.json"
    )


def test_returns_key_and_caches(served):
    cache = JwksCache(URL)
    assert cache.get_key("k1")["kty"] == "RSA"
    cache.get_key("k1")
    assert served.calls == 1


def test_refreshes_after_ttl(served):
    clock = FakeClock()
    cache = JwksCache(URL, ttl_seconds=60, clock=clock)
    cache.get_key("k1")
    clock.now += 61
    cache.get_key("k1")
    assert served.calls == 2


def test_unknown_kid_refreshes_once_then_fails(served):
    cache = JwksCache(URL)
    cache.get_key("k1")
    with pytest.raises(JwksError, match="Unknown signing key id"):
        cache.get_key("missing")
    assert served.calls == 2  # first fetch plus one refresh


def test_rotated_key_is_found_after_refresh(served):
    cache = JwksCache(URL)
    cache.get_key("k1")
    served.keys = [{"kid": "k2", "kty": "RSA"}]
    assert cache.get_key("k2")["kid"] == "k2"


def test_fetch_failure_raises_and_leaves_cache_empty(served):
    served.fail = True
    cache = JwksCache(URL)
    with pytest.raises(JwksError, match="Could not fetch"):
        cache.get_key("k1")
    served.fail = False
    assert cache.get_key("k1")["kid"] == "k1"


def test_bad_response_shape_raises(monkeypatch):
    def fake_get(url, timeout):
        return httpx.Response(200, json={"nope": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(auth_service.httpx, "get", fake_get)
    with pytest.raises(JwksError):
        JwksCache(URL).get_key("k1")


def test_http_error_status_raises(monkeypatch):
    def fake_get(url, timeout):
        return httpx.Response(500, request=httpx.Request("GET", url))

    monkeypatch.setattr(auth_service.httpx, "get", fake_get)
    with pytest.raises(JwksError):
        JwksCache(URL).get_key("k1")
