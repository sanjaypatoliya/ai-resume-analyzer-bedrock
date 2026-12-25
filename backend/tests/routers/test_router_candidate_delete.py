"""DELETE /jobs/{job_id}/candidates/{candidate_id}: removes the file and the row, for the right people."""
from unittest.mock import patch

import boto3
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
JOBS = "/api/v1/jobs"


@pytest.fixture(autouse=True)
def setup(candidates_table):
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="test-bucket")


@pytest.fixture
def alice(make_headers):
    return make_headers("alice", ["recruiter"])


@pytest.fixture
def bob(make_headers):
    return make_headers("bob", ["recruiter"])


@pytest.fixture
def admin(make_headers):
    return make_headers("root", ["admin"])


def _job(headers):
    return client.post(JOBS, json={"title": "Dev", "description": "Python"}, headers=headers).json()["job_id"]


def _candidate(headers, job_id, name="cv.pdf"):
    """Upload and analyse one resume. Returns (candidate_id, s3_key)."""
    key = client.post(f"{JOBS}/{job_id}/upload", json={"file_names": [name]}, headers=headers).json()["uploads"][0]["s3_key"]
    boto3.client("s3", region_name="us-east-1").put_object(Bucket="test-bucket", Key=key, Body=b"pdf")
    analysis = {"overall_score": 70, "categories": [], "skills": [], "experience": [], "education": [], "suggestions": []}
    with patch("app.services.analysis_service.extract_text", return_value="t"), \
         patch("app.services.analysis_service.analyze_resume", return_value=analysis):
        response = client.post(f"{JOBS}/{job_id}/candidates", json={"s3_key": key}, headers=headers)
    return response.json()["candidate_id"], key


def _delete(job_id, candidate_id, headers=None):
    return client.delete(f"{JOBS}/{job_id}/candidates/{candidate_id}", headers=headers)


def _keys():
    page = boto3.client("s3", region_name="us-east-1").list_objects_v2(Bucket="test-bucket")
    return [o["Key"] for o in page.get("Contents", [])]


def _ids(job_id, headers):
    return [c["candidate_id"] for c in client.get(f"{JOBS}/{job_id}/candidates", headers=headers).json()]


def test_deletes_the_row_and_the_file_and_nothing_else(alice):
    job_id = _job(alice)
    gone, gone_key = _candidate(alice, job_id, "a.pdf")
    kept, kept_key = _candidate(alice, job_id, "b.pdf")

    assert _delete(job_id, gone, alice).status_code == 204

    assert _ids(job_id, alice) == [kept]
    assert _keys() == [kept_key]
    assert gone_key not in _keys()


def test_other_jobs_are_untouched(alice):
    first, second = _job(alice), _job(alice)
    gone, _ = _candidate(alice, first)
    kept, kept_key = _candidate(alice, second)

    _delete(first, gone, alice)

    assert _ids(second, alice) == [kept]
    assert _keys() == [kept_key]


def test_unknown_candidate_is_404(alice):
    job_id = _job(alice)
    assert _delete(job_id, "nope", alice).status_code == 404


def test_deleting_twice_is_404_the_second_time(alice):
    job_id = _job(alice)
    cid, _ = _candidate(alice, job_id)
    assert _delete(job_id, cid, alice).status_code == 204
    assert _delete(job_id, cid, alice).status_code == 404


def test_a_candidate_of_another_job_cannot_be_deleted_through_this_one(alice):
    first, second = _job(alice), _job(alice)
    cid, key = _candidate(alice, first)

    assert _delete(second, cid, alice).status_code == 404
    assert _ids(first, alice) == [cid]
    assert _keys() == [key]


def test_missing_file_still_removes_the_row(alice):
    job_id = _job(alice)
    cid, key = _candidate(alice, job_id)
    boto3.client("s3", region_name="us-east-1").delete_object(Bucket="test-bucket", Key=key)

    assert _delete(job_id, cid, alice).status_code == 204
    assert _ids(job_id, alice) == []


def test_failed_file_delete_keeps_the_row_so_it_can_be_retried(alice):
    job_id = _job(alice)
    cid, key = _candidate(alice, job_id)

    with patch("app.services.s3_service.delete_object", side_effect=RuntimeError("boom")), \
         pytest.raises(RuntimeError):
        _delete(job_id, cid, alice)

    assert _ids(job_id, alice) == [cid]
    assert _delete(job_id, cid, alice).status_code == 204
    assert _keys() == []


def test_a_key_outside_the_job_is_never_deleted(alice):
    """A row pointing at someone else's file removes the row only."""
    job_id = _job(alice)
    cid, _ = _candidate(alice, job_id)
    other = "uploads/other-job/u/cv.pdf"
    boto3.client("s3", region_name="us-east-1").put_object(Bucket="test-bucket", Key=other, Body=b"x")
    from app.services.dynamodb_service import _get_table
    from app.config import get_settings
    _get_table(get_settings().dynamodb_candidates_table).update_item(
        Key={"job_id": job_id, "candidate_id": cid},
        UpdateExpression="SET s3_key = :k",
        ExpressionAttributeValues={":k": other},
    )

    assert _delete(job_id, cid, alice).status_code == 204
    assert other in _keys()


def test_another_recruiter_gets_404_and_nothing_is_deleted(alice, bob):
    job_id = _job(alice)
    cid, key = _candidate(alice, job_id)

    assert _delete(job_id, cid, bob).status_code == 404
    assert _ids(job_id, alice) == [cid]
    assert _keys() == [key]


def test_admin_can_delete_in_any_job(alice, admin):
    job_id = _job(alice)
    cid, _ = _candidate(alice, job_id)

    assert _delete(job_id, cid, admin).status_code == 204
    assert _ids(job_id, alice) == []


def test_needs_a_role_and_a_token(alice, make_headers):
    job_id = _job(alice)
    cid, _ = _candidate(alice, job_id)

    assert _delete(job_id, cid).status_code == 401
    assert _delete(job_id, cid, make_headers("carol", [])).status_code == 403
    assert _ids(job_id, alice) == [cid]
