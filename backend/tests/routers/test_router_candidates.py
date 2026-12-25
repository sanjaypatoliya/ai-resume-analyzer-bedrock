"""POST /jobs/{job_id}/candidates: analyse one uploaded resume for a job."""
from unittest.mock import patch

import boto3
import pytest
from fastapi.testclient import TestClient

from app.main import app
from botocore.exceptions import ClientError
from structlog.testing import capture_logs

from app.services.bedrock_service import BedrockError

client = TestClient(app)

ANALYSIS = {
    "overall_score": 81,
    "categories": [{"name": "Skills Match", "score": 80, "rationale": "Good"}],
    "skills": ["Python"],
    "experience": [{"title": "Dev", "company": "Acme", "duration": "2021-2024"}],
    "education": [{"degree": "BS CS", "institution": "Uni", "year": "2020"}],
    "suggestions": ["Add keywords"],
    "candidate_name": "Asha Rao",
    "candidate_email": "asha@example.com",
}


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
def analyzed():
    """Replace extraction and scoring; yields the scoring mock so tests can count calls."""
    with patch("app.services.analysis_service.extract_text", return_value="Resume text"), \
         patch("app.services.analysis_service.analyze_resume", return_value=ANALYSIS) as analyze:
        yield analyze


def _job(headers, description="Python and FastAPI"):
    response = client.post("/api/v1/jobs", json={"title": "Dev", "description": description}, headers=headers)
    return response.json()["job_id"]


def _uploaded(headers, job_id, name="cv.pdf"):
    """Get a real key from the upload endpoint and put a file there."""
    response = client.post(f"/api/v1/jobs/{job_id}/upload", json={"file_names": [name]}, headers=headers)
    key = response.json()["uploads"][0]["s3_key"]
    boto3.client("s3", region_name="us-east-1").put_object(Bucket="test-bucket", Key=key, Body=b"pdf")
    return key


def _add(job_id, key, headers):
    return client.post(f"/api/v1/jobs/{job_id}/candidates", json={"s3_key": key}, headers=headers)


def test_analyses_the_file_and_returns_the_candidate(alice, analyzed):
    job_id = _job(alice)
    key = _uploaded(alice, job_id)

    response = _add(job_id, key, alice)

    assert response.status_code == 200
    data = response.json()
    assert data["job_id"] == job_id
    assert data["file_name"] == "cv.pdf"
    assert data["s3_key"] == key
    assert data["status"] == "done"
    assert data["overall_score"] == 81
    assert data["candidate_name"] == "Asha Rao"
    assert data["candidate_email"] == "asha@example.com"
    assert data["skills"] == ["Python"]


def test_job_description_comes_from_the_stored_job(alice, analyzed):
    job_id = _job(alice, "Needs Rust")
    _add(job_id, _uploaded(alice, job_id), alice)
    assert analyzed.call_args.kwargs["job_description"] == "Needs Rust"


def test_row_is_stored_in_the_candidates_table(alice, analyzed, candidates_table):
    job_id = _job(alice)
    key = _uploaded(alice, job_id)
    candidate_id = _add(job_id, key, alice).json()["candidate_id"]

    row = candidates_table.get_item(Key={"job_id": job_id, "candidate_id": candidate_id})["Item"]
    assert row["owner_id"] == "alice"
    assert row["status"] == "done"
    assert row["overall_score"] == 81
    assert row["categories"][0]["name"] == "Skills Match"


def test_name_and_email_may_be_missing(alice):
    job_id = _job(alice)
    key = _uploaded(alice, job_id)
    analysis = {**ANALYSIS, "candidate_name": None, "candidate_email": None}
    with patch("app.services.analysis_service.extract_text", return_value="t"), \
         patch("app.services.analysis_service.analyze_resume", return_value=analysis):
        data = _add(job_id, key, alice).json()
    assert data["candidate_name"] is None
    assert data["candidate_email"] is None


def test_same_key_twice_returns_the_same_candidate_without_a_second_analysis(alice, analyzed):
    job_id = _job(alice)
    key = _uploaded(alice, job_id)

    first = _add(job_id, key, alice).json()
    second = _add(job_id, key, alice).json()

    assert second == first
    assert analyzed.call_count == 1


def test_two_files_make_two_candidates(alice, analyzed):
    job_id = _job(alice)
    a = _add(job_id, _uploaded(alice, job_id, "a.pdf"), alice).json()
    b = _add(job_id, _uploaded(alice, job_id, "b.pdf"), alice).json()
    assert a["candidate_id"] != b["candidate_id"]


def test_admin_can_analyse_for_any_job(alice, admin, analyzed):
    job_id = _job(alice)
    key = _uploaded(alice, job_id)
    assert _add(job_id, key, admin).status_code == 200


def test_another_recruiters_job_is_404(alice, bob, analyzed):
    job_id = _job(alice)
    key = _uploaded(alice, job_id)
    assert _add(job_id, key, bob).status_code == 404
    analyzed.assert_not_called()


def test_unknown_job_is_404(alice, analyzed):
    assert _add("no-such-job", "uploads/alice/no-such-job/x/cv.pdf", alice).status_code == 404


def test_requires_a_token_and_a_group(alice, make_headers, analyzed):
    job_id = _job(alice)
    key = _uploaded(alice, job_id)
    assert client.post(f"/api/v1/jobs/{job_id}/candidates", json={"s3_key": key}).status_code == 401
    assert _add(job_id, key, make_headers("carol", [])).status_code == 403


@pytest.mark.parametrize(
    "key",
    [
        "uploads/some-uuid/cv.pdf",                          # old open upload
        "uploads/bob/other-job/u/cv.pdf",                    # someone else's job
        "results/alice/{job}/u/cv.pdf",                      # outside uploads/
        "uploads/alice/{job}",                               # prefix without the slash
        "uploads/alice/{job}x/u/cv.pdf",                     # job id with a suffix
        "uploads/alice/{job}/../other/u/cv.pdf",             # climbs out of the job
    ],
)
def test_key_outside_the_jobs_prefix_is_403(alice, analyzed, key):
    job_id = _job(alice)
    assert _add(job_id, key.format(job=job_id), alice).status_code == 403
    analyzed.assert_not_called()


def test_a_key_from_another_job_of_the_same_owner_is_403(alice, analyzed):
    job_a = _job(alice)
    job_b = _job(alice)
    key_b = _uploaded(alice, job_b)
    assert _add(job_a, key_b, alice).status_code == 403


def test_file_not_in_s3_is_404(alice, analyzed):
    job_id = _job(alice)
    key = f"uploads/alice/{job_id}/u/missing.pdf"
    assert _add(job_id, key, alice).status_code == 404
    analyzed.assert_not_called()


def test_missing_key_is_422(alice):
    job_id = _job(alice)
    assert client.post(f"/api/v1/jobs/{job_id}/candidates", json={}, headers=alice).status_code == 422


@pytest.mark.parametrize(
    "code, status, retry_after",
    [("ThrottlingException", 503, "10"), ("ModelTimeoutException", 504, None), ("AccessDeniedException", 500, None)],
)
def test_bedrock_errors_map_to_http_status(alice, candidates_table, code, status, retry_after):
    job_id = _job(alice)
    key = _uploaded(alice, job_id)
    with patch("app.services.analysis_service.extract_text", return_value="t"), \
         patch("app.services.analysis_service.analyze_resume", side_effect=BedrockError(code, "msg")):
        response = _add(job_id, key, alice)
    assert response.status_code == status
    assert response.headers.get("Retry-After") == retry_after
    assert candidates_table.scan()["Items"] == []


def test_unreadable_resume_is_422_and_nothing_is_stored(alice, candidates_table):
    job_id = _job(alice)
    key = _uploaded(alice, job_id)
    with patch("app.services.analysis_service.extract_text", side_effect=RuntimeError("No text found")):
        response = _add(job_id, key, alice)
    assert response.status_code == 422
    assert candidates_table.scan()["Items"] == []


def test_unexpected_bedrock_error_is_logged_with_its_code(alice, candidates_table):
    job_id = _job(alice)
    key = _uploaded(alice, job_id)
    error = BedrockError("AccessDeniedException", "AI analysis failed")
    with patch("app.services.analysis_service.extract_text", return_value="t"), \
         patch("app.services.analysis_service.analyze_resume", side_effect=error), \
         capture_logs() as logs:
        _add(job_id, key, alice)
    alert = [entry for entry in logs if entry["event"] == "candidate_bedrock_unexpected"]
    assert alert and alert[0]["code"] == "AccessDeniedException"
    assert alert[0]["log_level"] == "error"


def test_aws_error_text_does_not_reach_the_client(alice, candidates_table):
    job_id = _job(alice)
    key = _uploaded(alice, job_id)
    aws = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "arn:aws:iam::123456789012:role/secret"}},
        "Converse",
    )
    with patch("app.services.analysis_service.extract_text", return_value="t"), \
         patch("app.services.bedrock_service._bedrock_client") as bedrock:
        bedrock.return_value.converse.side_effect = aws
        response = _add(job_id, key, alice)
    assert response.status_code == 500
    assert response.json()["detail"] == "AI analysis failed"
    assert "arn:aws" not in response.text


def test_bad_model_answer_is_422_with_its_message(alice, candidates_table):
    job_id = _job(alice)
    key = _uploaded(alice, job_id)
    error = RuntimeError("Failed to parse AI response — try again")
    with patch("app.services.analysis_service.extract_text", return_value="t"), \
         patch("app.services.analysis_service.analyze_resume", side_effect=error):
        response = _add(job_id, key, alice)
    assert response.status_code == 422
    assert response.json()["detail"] == "Failed to parse AI response — try again"
    assert candidates_table.scan()["Items"] == []
