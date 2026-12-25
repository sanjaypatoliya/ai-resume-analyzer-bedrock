import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import auth
from app.auth import ADMIN, RECRUITER, require_role
from app.config import Settings
from app.services.auth_service import CurrentUser, JwksCache, JwksError

POOL = "us-east-1_pool"
CLIENT = "client-123"
ISSUER = f"https://cognito-idp.us-east-1.amazonaws.com/{POOL}"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _token(groups=None, **overrides):
    claims = {
        "sub": "user-1",
        "iss": ISSUER,
        "client_id": CLIENT,
        "token_use": "access",
        "exp": int(time.time()) + 600,
    }
    if groups is not None:
        claims["cognito:groups"] = groups
    claims.update(overrides)
    return jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": "k1"})


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("COGNITO_USER_POOL_ID", POOL)
    monkeypatch.setenv("COGNITO_CLIENT_ID", CLIENT)
    monkeypatch.setenv("COGNITO_REGION", "us-east-1")
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True)
    jwk.update(kid="k1", alg="RS256", use="sig")

    class StubCache(JwksCache):
        def get_key(self, kid):
            if kid != "k1":
                return super().get_key(kid)
            return jwk

    monkeypatch.setattr(auth, "_key_caches", {})
    monkeypatch.setattr(auth, "JwksCache", StubCache)


@pytest.fixture
def client(configured):
    app = FastAPI()

    @app.get("/me")
    def me(user: CurrentUser = Depends(auth.get_current_user)):
        return {"sub": user.sub, "groups": list(user.groups)}

    @app.get("/admin-only")
    def admin_only(user: CurrentUser = Depends(require_role(ADMIN))):
        return {"sub": user.sub}

    @app.get("/staff")
    def staff(user: CurrentUser = Depends(require_role(ADMIN, RECRUITER))):
        return {"sub": user.sub}

    return TestClient(app)


def test_valid_token_returns_user(client):
    r = client.get("/me", headers=_bearer(_token(["recruiter"])))
    assert r.status_code == 200
    assert r.json() == {"sub": "user-1", "groups": ["recruiter"]}


def test_missing_header_is_401_with_challenge(client):
    r = client.get("/me")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


def test_garbage_token_is_401(client):
    assert client.get("/me", headers=_bearer("nope")).status_code == 401


def test_expired_token_is_401(client):
    assert client.get("/me", headers=_bearer(_token(["admin"], exp=int(time.time()) - 5))).status_code == 401


def test_non_bearer_scheme_is_401(client):
    assert client.get("/me", headers={"Authorization": "Basic abc"}).status_code == 401


def test_admin_route_allows_admin(client):
    assert client.get("/admin-only", headers=_bearer(_token(["admin"]))).status_code == 200


def test_admin_route_refuses_recruiter_with_403(client):
    assert client.get("/admin-only", headers=_bearer(_token(["recruiter"]))).status_code == 403


def test_user_in_no_group_gets_403(client):
    assert client.get("/staff", headers=_bearer(_token())).status_code == 403


def test_either_role_accepted(client):
    assert client.get("/staff", headers=_bearer(_token(["recruiter"]))).status_code == 200
    assert client.get("/staff", headers=_bearer(_token(["admin"]))).status_code == 200


def test_unknown_group_gets_403(client):
    assert client.get("/staff", headers=_bearer(_token(["viewer"]))).status_code == 403


def test_pool_not_configured_is_401_even_with_a_token(client, monkeypatch):
    monkeypatch.delenv("COGNITO_USER_POOL_ID")
    assert client.get("/me", headers=_bearer(_token(["admin"]))).status_code == 401


def test_client_id_not_configured_is_401(client, monkeypatch):
    monkeypatch.delenv("COGNITO_CLIENT_ID")
    assert client.get("/me", headers=_bearer(_token(["admin"]))).status_code == 401


def test_key_fetch_failure_is_503(client, monkeypatch):
    def boom(self, kid):
        raise JwksError("Could not fetch signing keys")

    monkeypatch.setattr(auth, "_key_caches", {})
    monkeypatch.setattr(auth, "JwksCache", type("Broken", (JwksCache,), {"get_key": boom}))
    r = client.get("/me", headers=_bearer(_token(["admin"])))
    assert r.status_code == 503


def test_key_cache_is_shared_between_requests(client):
    client.get("/me", headers=_bearer(_token(["admin"])))
    client.get("/me", headers=_bearer(_token(["admin"])))
    assert len(auth._key_caches) == 1


def test_require_role_needs_a_role():
    with pytest.raises(ValueError):
        require_role()


def test_settings_default_to_login_off():
    s = Settings(_env_file=None)
    assert s.cognito_user_pool_id is None
    assert s.cognito_client_id is None
    assert s.cognito_region == "us-east-1"
