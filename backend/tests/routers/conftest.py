import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app import auth
from app.services.auth_service import JwksCache

POOL = "us-east-1_testpool"
CLIENT = "test-client"
ISSUER = f"https://cognito-idp.us-east-1.amazonaws.com/{POOL}"
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def make_headers(monkeypatch):
    """Return a function that builds an Authorization header for a user.

    Tokens are signed with a local key and the pool's key fetch is replaced, so
    the real token check runs without any network or AWS call.
    """
    monkeypatch.setenv("COGNITO_USER_POOL_ID", POOL)
    monkeypatch.setenv("COGNITO_CLIENT_ID", CLIENT)
    monkeypatch.setenv("COGNITO_REGION", "us-east-1")
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(_KEY.public_key(), as_dict=True)
    jwk.update(kid="k1", alg="RS256", use="sig")

    class LocalKeys(JwksCache):
        def get_key(self, kid):
            return jwk

    monkeypatch.setattr(auth, "_key_caches", {})
    monkeypatch.setattr(auth, "JwksCache", LocalKeys)

    def build(sub: str, groups: list[str] | None = None) -> dict[str, str]:
        claims = {
            "sub": sub,
            "iss": ISSUER,
            "client_id": CLIENT,
            "token_use": "access",
            "exp": int(time.time()) + 600,
        }
        if groups is not None:
            claims["cognito:groups"] = groups
        token = jwt.encode(claims, _KEY, algorithm="RS256", headers={"kid": "k1"})
        return {"Authorization": f"Bearer {token}"}

    return build
