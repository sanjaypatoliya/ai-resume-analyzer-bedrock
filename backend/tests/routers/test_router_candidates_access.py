"""Who may upload to, analyse into and read which job's candidates.

Goes through the real routes and the real token check, with two recruiters and an admin.
"""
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


@pytest.fixture
def scoring():
    """Replace extraction and scoring; yields the scoring mock so tests can count calls."""
    analysis = {
        "overall_score": 70,
        "categories": [],
        "skills": [],
        "experience": [],
        "education": [],
        "suggestions": [],
    }
    with patch("app.services.analysis_service.extract_text", return_value="t"), \
         patch("app.services.analysis_service.analyze_resume", return_value=analysis) as analyze:
        yield analyze


def _job(headers):
    return client.post(JOBS, json={"title": "Dev", "description": "Python"}, headers=headers).json()["job_id"]


def _put(key):
    boto3.client("s3", region_name="us-east-1").put_object(Bucket="test-bucket", Key=key, Body=b"pdf")


def _upload_key(headers, job_id, name="cv.pdf"):
    response = client.post(f"{JOBS}/{job_id}/upload", json={"file_names": [name]}, headers=headers)
    key = response.json()["uploads"][0]["s3_key"]
    _put(key)
    return key


def _add(headers, job_id, key):
    return client.post(f"{JOBS}/{job_id}/candidates", json={"s3_key": key}, headers=headers)


def _ids(headers, job_id):
    return [c["candidate_id"] for c in client.get(f"{JOBS}/{job_id}/candidates", headers=headers).json()]


def test_other_recruiter_gets_no_upload_urls_for_my_job(alice, bob):
    job_id = _job(alice)
    response = client.post(f"{JOBS}/{job_id}/upload", json={"file_names": ["cv.pdf"]}, headers=bob)
    assert response.status_code == 404


def test_other_recruiter_cannot_analyse_into_my_job(alice, bob, scoring):
    job_id = _job(alice)
    key = _upload_key(alice, job_id)
    assert _add(bob, job_id, key).status_code == 404
    scoring.assert_not_called()


def test_other_recruiter_cannot_list_my_candidates(alice, bob, scoring):
    job_id = _job(alice)
    _add(alice, job_id, _upload_key(alice, job_id))
    assert client.get(f"{JOBS}/{job_id}/candidates", headers=bob).status_code == 404


def test_my_file_cannot_be_analysed_into_someone_elses_job(alice, bob, scoring):
    alice_job = _job(alice)
    bob_job = _job(bob)
    alice_key = _upload_key(alice, alice_job)

    assert _add(bob, bob_job, alice_key).status_code == 403
    scoring.assert_not_called()
    assert _ids(bob, bob_job) == []


def test_a_key_made_by_someone_else_for_my_job_is_403(alice, bob, scoring):
    """Bob uploads under his own prefix, then names Alice's job id in the key."""
    alice_job = _job(alice)
    bob_job = _job(bob)
    bobs_key = _upload_key(bob, bob_job)
    forged = bobs_key.replace(bob_job, alice_job)
    _put(forged)

    assert _add(alice, alice_job, forged).status_code == 403
    scoring.assert_not_called()


def test_each_recruiter_sees_only_their_own_candidates(alice, bob, scoring):
    alice_job = _job(alice)
    bob_job = _job(bob)
    a = _add(alice, alice_job, _upload_key(alice, alice_job)).json()["candidate_id"]
    b = _add(bob, bob_job, _upload_key(bob, bob_job)).json()["candidate_id"]

    assert _ids(alice, alice_job) == [a]
    assert _ids(bob, bob_job) == [b]


def test_the_same_file_name_in_two_jobs_makes_separate_candidates(alice, bob, scoring):
    alice_job = _job(alice)
    bob_job = _job(bob)
    a = _add(alice, alice_job, _upload_key(alice, alice_job, "same.pdf")).json()
    b = _add(bob, bob_job, _upload_key(bob, bob_job, "same.pdf")).json()
    assert a["candidate_id"] != b["candidate_id"]
    assert a["job_id"] != b["job_id"]


def test_keys_outside_the_jobs_prefix_are_refused(alice, scoring):
    job_id = _job(alice)
    old_key = "uploads/some-uuid/cv.pdf"  # the shape the removed open upload route produced
    _put(old_key)

    assert _add(alice, job_id, old_key).status_code == 403
    scoring.assert_not_called()


def test_admin_works_with_every_recruiters_jobs(alice, bob, admin, scoring):
    alice_job = _job(alice)
    bob_job = _job(bob)
    a = _add(alice, alice_job, _upload_key(alice, alice_job)).json()["candidate_id"]
    b = _add(bob, bob_job, _upload_key(bob, bob_job)).json()["candidate_id"]

    assert _ids(admin, alice_job) == [a]
    assert _ids(admin, bob_job) == [b]


def test_admin_uploads_land_under_the_job_owners_prefix_and_are_accepted(alice, admin, scoring):
    job_id = _job(alice)
    key = _upload_key(admin, job_id)

    assert key.startswith(f"uploads/alice/{job_id}/")
    assert _add(admin, job_id, key).status_code == 200
    assert _add(alice, job_id, key).status_code == 200  # the owner sees it too, no second analysis
    assert scoring.call_count == 1


def test_a_user_with_no_group_can_do_none_of_it(alice, make_headers, scoring):
    job_id = _job(alice)
    key = _upload_key(alice, job_id)
    nobody = make_headers("carol", [])

    assert client.post(f"{JOBS}/{job_id}/upload", json={"file_names": ["a.pdf"]}, headers=nobody).status_code == 403
    assert _add(nobody, job_id, key).status_code == 403
    assert client.get(f"{JOBS}/{job_id}/candidates", headers=nobody).status_code == 403
