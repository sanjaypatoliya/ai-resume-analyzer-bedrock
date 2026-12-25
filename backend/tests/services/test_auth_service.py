import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.services import auth_service
from app.services.auth_service import AuthError, CurrentUser, JwksCache, JwksError, verify_token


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


# ---- verify_token ----

ISSUER = "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_pool"
CLIENT_ID = "client-123"


def _make_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


KEY = _make_key()
OTHER_KEY = _make_key()


def _jwk(private_key, kid):
    data = jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    return {**data, "kid": kid, "alg": "RS256", "use": "sig"}


def _token(private_key=KEY, kid="k1", alg="RS256", **overrides):
    claims = {
        "sub": "user-1",
        "iss": ISSUER,
        "client_id": CLIENT_ID,
        "token_use": "access",
        "exp": int(time.time()) + 600,
        "cognito:groups": ["recruiter"],
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, private_key, algorithm=alg, headers={"kid": kid})


@pytest.fixture
def keys(served):
    served.keys = [_jwk(KEY, "k1")]
    return JwksCache(URL)


def _verify(token, keys):
    return verify_token(token, keys=keys, issuer=ISSUER, client_id=CLIENT_ID)


def test_valid_token_returns_user(keys):
    assert _verify(_token(), keys) == CurrentUser(sub="user-1", groups=("recruiter",))


def test_two_groups(keys):
    user = _verify(_token(**{"cognito:groups": ["admin", "recruiter"]}), keys)
    assert user.groups == ("admin", "recruiter")


def test_no_groups_claim_gives_empty_groups(keys):
    assert _verify(_token(**{"cognito:groups": None}), keys).groups == ()


def test_expired_token_rejected(keys):
    with pytest.raises(AuthError):
        _verify(_token(exp=int(time.time()) - 10), keys)


def test_missing_expiry_rejected(keys):
    with pytest.raises(AuthError):
        _verify(_token(exp=None), keys)


def test_wrong_issuer_rejected(keys):
    with pytest.raises(AuthError):
        _verify(_token(iss="https://evil.example/pool"), keys)


def test_wrong_client_rejected(keys):
    with pytest.raises(AuthError, match="another app client"):
        _verify(_token(client_id="someone-else"), keys)


def test_id_token_rejected(keys):
    with pytest.raises(AuthError, match="Not an access token"):
        _verify(_token(token_use="id"), keys)


def test_signed_with_another_key_rejected(keys):
    with pytest.raises(AuthError):
        _verify(_token(private_key=OTHER_KEY), keys)


def test_unknown_kid_rejected(keys):
    with pytest.raises(AuthError):
        _verify(_token(kid="nope"), keys)


def test_hs256_token_rejected(keys):
    forged = jwt.encode(
        {"sub": "x", "iss": ISSUER, "client_id": CLIENT_ID, "token_use": "access", "exp": int(time.time()) + 60},
        "a-shared-secret-that-is-long-enough-123",
        algorithm="HS256",
        headers={"kid": "k1"},
    )
    with pytest.raises(AuthError, match="Unsupported token header"):
        _verify(forged, keys)


def test_unsigned_token_rejected(keys):
    none_token = jwt.encode({"sub": "x"}, None, algorithm="none", headers={"kid": "k1"})
    with pytest.raises(AuthError):
        _verify(none_token, keys)


def test_garbage_rejected(keys):
    with pytest.raises(AuthError):
        _verify("not-a-token", keys)


def test_token_without_kid_rejected(keys):
    token = jwt.encode({"sub": "x"}, KEY, algorithm="RS256")
    with pytest.raises(AuthError, match="Unsupported token header"):
        _verify(token, keys)


def test_bad_groups_claim_rejected(keys):
    with pytest.raises(AuthError, match="groups"):
        _verify(_token(**{"cognito:groups": "admin"}), keys)


def test_key_fetch_failure_is_not_an_auth_error(served):
    served.fail = True
    with pytest.raises(JwksError) as info:
        _verify(_token(), JwksCache(URL))
    assert not isinstance(info.value, AuthError)


def test_issuer_url():
    assert auth_service.issuer_url("us-east-1", "us-east-1_pool") == ISSUER
