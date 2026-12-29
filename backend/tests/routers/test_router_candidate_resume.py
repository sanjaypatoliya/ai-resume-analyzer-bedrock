"""GET /jobs/{job_id}/candidates/{candidate_id}/resume: a short-lived link to the PDF, for the right people."""
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import boto3
import pytest
import structlog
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
    analysis = {"overall_score": 70, "categories": [], "skills": [], "experience": [], "education": []}
    with patch("app.services.analysis_service.extract_text", return_value="t"), \
         patch("app.services.analysis_service.analyze_resume", return_value=analysis):
        response = client.post(f"{JOBS}/{job_id}/candidates", json={"s3_key": key}, headers=headers)
    return response.json()["candidate_id"], key


def _resume(job_id, candidate_id, headers=None):
    return client.get(f"{JOBS}/{job_id}/candidates/{candidate_id}/resume", headers=headers)


def test_recruiter_gets_a_link_for_their_own_candidate(alice):
    job_id = _job(alice)
    candidate_id, key = _candidate(alice, job_id)
    response = _resume(job_id, candidate_id, alice)
    assert response.status_code == 200
    url = response.json()["url"]
    assert urlparse(url).path.endswith(key)


def test_link_shows_the_pdf_inline_and_expires_soon(alice):
    job_id = _job(alice)
    candidate_id, _ = _candidate(alice, job_id)
    query = parse_qs(urlparse(_resume(job_id, candidate_id, alice).json()["url"]).query)
    assert query["response-content-type"] == ["application/pdf"]
    assert query["response-content-disposition"] == ["inline"]
    assert query["X-Amz-Expires"] == ["300"]


def test_admin_can_get_a_link_for_any_job(alice, admin):
    job_id = _job(alice)
    candidate_id, _ = _candidate(alice, job_id)
    assert _resume(job_id, candidate_id, admin).status_code == 200


def test_another_recruiter_gets_404(alice, bob):
    job_id = _job(alice)
    candidate_id, _ = _candidate(alice, job_id)
    assert _resume(job_id, candidate_id, bob).status_code == 404


def test_unknown_candidate_gets_404(alice):
    job_id = _job(alice)
    assert _resume(job_id, "no-such-candidate", alice).status_code == 404


def test_missing_file_gets_404(alice):
    job_id = _job(alice)
    candidate_id, key = _candidate(alice, job_id)
    boto3.client("s3", region_name="us-east-1").delete_object(Bucket="test-bucket", Key=key)
    assert _resume(job_id, candidate_id, alice).status_code == 404


def test_login_is_required(alice):
    job_id = _job(alice)
    candidate_id, _ = _candidate(alice, job_id)
    assert _resume(job_id, candidate_id).status_code == 401


def test_link_and_file_name_stay_out_of_the_logs(alice):
    job_id = _job(alice)
    candidate_id, _ = _candidate(alice, job_id, name="Jane Secret Resume.pdf")
    with structlog.testing.capture_logs() as logs:
        url = _resume(job_id, candidate_id, alice).json()["url"]
    text = str(logs)
    assert "Jane" not in text
    assert "X-Amz-Signature" not in text
    assert url not in text
