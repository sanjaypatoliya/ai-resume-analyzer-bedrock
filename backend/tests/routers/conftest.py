import time

import boto3
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from moto import mock_aws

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


@pytest.fixture
def candidates_table(jobs_table, monkeypatch):
    monkeypatch.setenv("DYNAMODB_CANDIDATES_TABLE", "test-candidates")
    table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
        TableName="test-candidates",
        KeySchema=[
            {"AttributeName": "job_id", "KeyType": "HASH"},
            {"AttributeName": "candidate_id", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "job_id", "AttributeType": "S"},
            {"AttributeName": "candidate_id", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    table.wait_until_exists()
    yield table


@pytest.fixture
def jobs_table(monkeypatch):
    monkeypatch.setenv("DYNAMODB_JOBS_TABLE", "test-jobs")
    with mock_aws():
        table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
            TableName="test-jobs",
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": "job_id", "AttributeType": "S"},
                {"AttributeName": "owner_id", "AttributeType": "S"},
                {"AttributeName": "created_at", "AttributeType": "S"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "owner-index",
                    "KeySchema": [
                        {"AttributeName": "owner_id", "KeyType": "HASH"},
                        {"AttributeName": "created_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        table.wait_until_exists()
        yield


@pytest.fixture
def uploads_bucket(candidates_table):
    """The test bucket, inside the same mocked AWS as the tables."""
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="test-bucket")
