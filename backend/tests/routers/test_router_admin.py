"""Admin routes: delete a user's data and reassign their jobs. Admin only."""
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


def _delete(user_id, headers=None, jobs=True, **params):
    """Deletes with `delete_jobs=true` by default, since most tests are about what gets removed."""
    params = {**({"delete_jobs": "true"} if jobs else {}), **params}
    return client.delete(f"/api/v1/admin/users/{user_id}/data", headers=headers, params=params)


def _reassign(user_id, new_owner, headers=None):
    return client.post(
        f"/api/v1/admin/users/{user_id}/reassign-jobs", json={"new_owner_id": new_owner}, headers=headers
    )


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


# --- the delete is refused while the user still owns jobs ---

def test_delete_is_refused_with_409_while_the_user_has_jobs(alice, admin):
    job_id = _candidate(alice, files=2)

    response = _delete(ALICE, admin, jobs=False)

    assert response.status_code == 409
    assert "1 job" in response.json()["detail"]
    assert client.get(f"{JOBS}/{job_id}", headers=alice).status_code == 200
    assert len(client.get(f"{JOBS}/{job_id}/candidates", headers=alice).json()) == 2


def test_delete_without_jobs_needs_no_flag(admin):
    assert _delete(ALICE, admin, jobs=False).json() == {"files": 0, "candidates": 0, "jobs": 0}


def test_dry_run_reports_counts_and_deletes_nothing(alice, admin):
    job_id = _candidate(alice, files=2)

    response = _delete(ALICE, admin, jobs=False, dry_run="true")

    assert response.status_code == 200
    assert response.json() == {"files": 2, "candidates": 2, "jobs": 1}
    assert len(client.get(f"{JOBS}/{job_id}/candidates", headers=alice).json()) == 2


def test_dry_run_is_admin_only(alice):
    assert _delete(ALICE, alice, jobs=False, dry_run="true").status_code == 403


# --- reassign ---

def test_reassign_moves_jobs_and_access(alice, bob, admin):
    job_id = _candidate(alice, files=2)

    response = _reassign(ALICE, BOB, admin)

    assert response.status_code == 200
    assert response.json() == {"jobs": 1}
    assert client.get(f"{JOBS}/{job_id}", headers=alice).status_code == 404
    assert client.get(JOBS, headers=alice).json() == []
    assert client.get(f"{JOBS}/{job_id}", headers=bob).status_code == 200
    assert len(client.get(f"{JOBS}/{job_id}/candidates", headers=bob).json()) == 2


def test_reassigned_jobs_keep_working_for_the_new_owner(alice, bob, admin):
    job_id = _candidate(alice)
    _reassign(ALICE, BOB, admin)

    upload = client.post(f"{JOBS}/{job_id}/upload", json={"file_names": ["new.pdf"]}, headers=bob)
    assert upload.status_code == 200
    assert client.delete(f"{JOBS}/{job_id}", headers=bob).status_code == 204
    keys = boto3.client("s3", region_name="us-east-1").list_objects_v2(Bucket="test-bucket")
    assert keys.get("Contents", []) == []


def test_deleting_the_old_user_after_reassign_keeps_the_jobs(alice, bob, admin):
    job_id = _candidate(alice, files=2)
    _reassign(ALICE, BOB, admin)

    assert _delete(ALICE, admin, jobs=False).json() == {"files": 0, "candidates": 0, "jobs": 0}
    assert len(client.get(f"{JOBS}/{job_id}/candidates", headers=bob).json()) == 2


def test_the_new_owners_data_is_found_by_a_later_delete(alice, bob, admin):
    _candidate(alice, files=2)
    _reassign(ALICE, BOB, admin)

    assert _delete(BOB, admin).json() == {"files": 2, "candidates": 2, "jobs": 1}


def test_reassign_leaves_other_users_jobs_alone(alice, bob, admin):
    _candidate(alice)
    bobs_job = _candidate(bob)
    admins_job = _candidate(admin)

    _reassign(ALICE, ROOT, admin)

    assert [j["job_id"] for j in client.get(JOBS, headers=bob).json()] == [bobs_job]
    assert client.get(f"{JOBS}/{admins_job}", headers=admin).status_code == 200


def test_reassign_twice_moves_nothing_the_second_time(alice, bob, admin):
    _candidate(alice)
    _reassign(ALICE, BOB, admin)
    assert _reassign(ALICE, BOB, admin).json() == {"jobs": 0}


def test_reassign_to_the_same_user_is_400(alice, admin):
    _candidate(alice)
    assert _reassign(ALICE, ALICE, admin).status_code == 400
    assert len(client.get(JOBS, headers=alice).json()) == 1


@pytest.mark.parametrize("bad", ["", "bob", "not-a-uuid"])
def test_reassign_needs_a_uuid_target(alice, admin, bad):
    _candidate(alice)
    assert _reassign(ALICE, bad, admin).status_code == 422
    assert client.post(
        f"/api/v1/admin/users/{ALICE}/reassign-jobs", json={}, headers=admin
    ).status_code == 422
    assert len(client.get(JOBS, headers=alice).json()) == 1


def test_reassign_user_id_must_be_a_uuid(alice, admin):
    assert _reassign("alice", BOB, admin).status_code == 422


def test_reassign_is_admin_only(alice, bob, make_headers):
    _candidate(alice)
    assert _reassign(ALICE, BOB, alice).status_code == 403
    assert _reassign(ALICE, BOB, make_headers("carol", [])).status_code == 403
    assert _reassign(ALICE, BOB).status_code == 401
    assert len(client.get(JOBS, headers=alice).json()) == 1
