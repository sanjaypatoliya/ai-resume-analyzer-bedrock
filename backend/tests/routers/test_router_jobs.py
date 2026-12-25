import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from app.main import app

client = TestClient(app)
URL = "/api/v1/jobs"
BODY = {"title": "Python developer", "description": "Build APIs"}


@pytest.fixture(autouse=True)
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
def alice(make_headers):
    return make_headers("alice", ["recruiter"])


def test_create_returns_201_and_owner_from_token(alice):
    response = client.post(URL, json={**BODY, "owner_id": "someone-else"}, headers=alice)
    assert response.status_code == 201
    job = response.json()
    assert job["owner_id"] == "alice"
    assert job["title"] == "Python developer"


def test_list_and_get(alice):
    job_id = client.post(URL, json=BODY, headers=alice).json()["job_id"]
    listed = client.get(URL, headers=alice).json()
    assert [j["job_id"] for j in listed] == [job_id]
    assert client.get(f"{URL}/{job_id}", headers=alice).json()["job_id"] == job_id


def test_patch_changes_only_given_fields(alice):
    job_id = client.post(URL, json=BODY, headers=alice).json()["job_id"]
    response = client.patch(f"{URL}/{job_id}", json={"title": "Senior"}, headers=alice)
    assert response.status_code == 200
    assert response.json()["title"] == "Senior"
    assert response.json()["description"] == "Build APIs"


def test_delete_returns_204_then_404(alice):
    job_id = client.post(URL, json=BODY, headers=alice).json()["job_id"]
    assert client.delete(f"{URL}/{job_id}", headers=alice).status_code == 204
    assert client.get(f"{URL}/{job_id}", headers=alice).status_code == 404


def test_unknown_job_is_404(alice):
    assert client.get(f"{URL}/nope", headers=alice).status_code == 404
    assert client.patch(f"{URL}/nope", json={"title": "x"}, headers=alice).status_code == 404
    assert client.delete(f"{URL}/nope", headers=alice).status_code == 404


def test_bad_bodies_are_422(alice):
    assert client.post(URL, json={"title": " ", "description": "d"}, headers=alice).status_code == 422
    assert client.post(URL, json={"title": "t"}, headers=alice).status_code == 422
    job_id = client.post(URL, json=BODY, headers=alice).json()["job_id"]
    assert client.patch(f"{URL}/{job_id}", json={}, headers=alice).status_code == 422


def test_no_token_is_401():
    for method, path in [("get", URL), ("post", URL), ("get", f"{URL}/x"), ("patch", f"{URL}/x"), ("delete", f"{URL}/x")]:
        response = getattr(client, method)(path)
        assert response.status_code == 401, (method, path)


def test_user_in_no_group_is_403(make_headers):
    assert client.get(URL, headers=make_headers("nobody")).status_code == 403


def test_unknown_role_is_403(make_headers):
    assert client.get(URL, headers=make_headers("v", ["viewer"])).status_code == 403
