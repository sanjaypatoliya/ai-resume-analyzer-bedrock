"""DELETE /admin/users/{user_id}/data: admin only, and what it removes."""
from unittest.mock import patch

import boto3
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
JOBS = "/api/v1/jobs"

ALICE = "11111111-1111-4111-8111-111111111111"
BOB = "22222222-2222-4222-8222-222222222222"
ROOT = "99999999-9999-4999-8999-999999999999"


@pytest.fixture(autouse=True)
def setup(candidates_table):
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="test-bucket")


@pytest.fixture
def alice(make_headers):
    return make_headers(ALICE, ["recruiter"])


@pytest.fixture
def bob(make_headers):
    return make_headers(BOB, ["recruiter"])


@pytest.fixture
def admin(make_headers):
    return make_headers(ROOT, ["admin"])


def _delete(user_id, headers=None):
    return client.delete(f"/api/v1/admin/users/{user_id}/data", headers=headers)


def _candidate(headers, files=1):
    """A job with `files` analysed resumes. Returns the job id."""
    job_id = client.post(JOBS, json={"title": "Dev", "description": "Python"}, headers=headers).json()["job_id"]
    analysis = {
        "overall_score": 70, "categories": [], "skills": [], "experience": [], "education": [], "suggestions": [],
    }
    for i in range(files):
        upload = client.post(f"{JOBS}/{job_id}/upload", json={"file_names": [f"{i}.pdf"]}, headers=headers)
        key = upload.json()["uploads"][0]["s3_key"]
        boto3.client("s3", region_name="us-east-1").put_object(Bucket="test-bucket", Key=key, Body=b"x")
        with patch("app.services.analysis_service.extract_text", return_value="t"), \
             patch("app.services.analysis_service.analyze_resume", return_value=analysis):
            assert client.post(f"{JOBS}/{job_id}/candidates", json={"s3_key": key}, headers=headers).status_code == 200
    return job_id


def test_admin_deletes_a_users_data_and_gets_the_counts(alice, admin):
    job_id = _candidate(alice, files=2)

    response = _delete(ALICE, admin)

    assert response.status_code == 200
    assert response.json() == {"files": 2, "candidates": 2, "jobs": 1}
    assert client.get(f"{JOBS}/{job_id}", headers=admin).status_code == 404
    assert client.get(JOBS, headers=alice).json() == []


def test_other_users_data_is_kept(alice, bob, admin):
    _candidate(alice)
    bobs_job = _candidate(bob, files=2)

    _delete(ALICE, admin)

    assert [j["job_id"] for j in client.get(JOBS, headers=bob).json()] == [bobs_job]
    assert len(client.get(f"{JOBS}/{bobs_job}/candidates", headers=bob).json()) == 2


def test_admins_own_data_is_kept_when_deleting_someone_else(alice, admin):
    _candidate(alice)
    admins_job = _candidate(admin)

    _delete(ALICE, admin)

    assert client.get(f"{JOBS}/{admins_job}", headers=admin).status_code == 200


def test_second_call_returns_zeros(alice, admin):
    _candidate(alice)
    _delete(ALICE, admin)
    assert _delete(ALICE, admin).json() == {"files": 0, "candidates": 0, "jobs": 0}


def test_recruiter_cannot_delete_anyones_data_not_even_their_own(alice, bob):
    _candidate(alice)
    assert _delete(BOB, alice).status_code == 403
    assert _delete(ALICE, alice).status_code == 403
    assert len(client.get(JOBS, headers=alice).json()) == 1


def test_user_without_a_group_gets_403(alice, make_headers):
    assert _delete(ALICE, make_headers("carol", [])).status_code == 403


def test_requires_a_token(alice):
    _candidate(alice)
    assert _delete(ALICE).status_code == 401
    assert len(client.get(JOBS, headers=alice).json()) == 1


@pytest.mark.parametrize("bad", ["alice", "123", "not-a-uuid", "11111111-1111-4111-8111"])
def test_user_id_must_be_a_uuid(alice, admin, bad):
    _candidate(alice)
    assert _delete(bad, admin).status_code == 422
    assert len(client.get(JOBS, headers=alice).json()) == 1
