"""Logs must not carry a person's name, email or resume text, whether a request works or fails."""
from unittest.mock import MagicMock, patch

import boto3
import pytest
import structlog
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
JOBS = "/api/v1/jobs"

FILE_NAME = "Jane_Smith_Resume.pdf"
RESUME_TEXT = "Jane Smith jane.smith@example.com SECRETRESUMETEXT built payment systems"
SENSITIVE = ["Jane", "Smith", "jane.smith", "SECRETRESUMETEXT", "payment systems"]


@pytest.fixture(autouse=True)
def setup(candidates_table):
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="test-bucket")


@pytest.fixture
def alice(make_headers):
    return make_headers("alice", ["recruiter"])


def _everything_logged(logs: list[dict]) -> str:
    return " ".join(repr(entry) for entry in logs)


def _upload(headers) -> tuple[str, str]:
    job_id = client.post(JOBS, json={"title": "Dev", "description": "Python"}, headers=headers).json()["job_id"]
    response = client.post(f"{JOBS}/{job_id}/upload", json={"file_names": [FILE_NAME]}, headers=headers)
    key = response.json()["uploads"][0]["s3_key"]
    boto3.client("s3", region_name="us-east-1").put_object(Bucket="test-bucket", Key=key, Body=b"pdf")
    return job_id, key


def _textract(start):
    """A Textract client that reads the resume text, or fails with a message naming the file."""
    fake = MagicMock()
    fake.start_document_text_detection.side_effect = start
    fake.start_document_text_detection.return_value = {"JobId": "t1"}
    fake.get_document_text_detection.return_value = {
        "JobStatus": "SUCCEEDED",
        "Blocks": [{"BlockType": "LINE", "Text": RESUME_TEXT}],
    }
    return fake


ANALYSIS = {
    "overall_score": 70, "candidate_name": "Jane Smith", "candidate_email": "jane.smith@example.com",
    "categories": [], "skills": ["payment systems"], "experience": [], "education": [], "suggestions": [],
}


def test_a_successful_upload_and_analysis_logs_no_personal_data(alice):
    with structlog.testing.capture_logs() as logs:
        job_id, key = _upload(alice)
        with patch("app.services.textract_service._get_client", return_value=_textract(None)), \
             patch("app.services.analysis_service.analyze_resume", return_value=ANALYSIS):
            response = client.post(f"{JOBS}/{job_id}/candidates", json={"s3_key": key}, headers=alice)
        assert response.status_code == 200

    text = _everything_logged(logs)
    assert logs, "the flow should log something, or this test proves nothing"
    assert "textract_start" in text and "candidate_saved" in text
    for secret in SENSITIVE:
        assert secret not in text


def test_a_textract_failure_logs_and_returns_no_file_name(alice):
    error = Exception(f"AccessDenied reading s3://test-bucket/uploads/x/{FILE_NAME}: {RESUME_TEXT}")
    with structlog.testing.capture_logs() as logs:
        job_id, key = _upload(alice)
        with patch("app.services.textract_service._get_client", return_value=_textract(error)):
            response = client.post(f"{JOBS}/{job_id}/candidates", json={"s3_key": key}, headers=alice)
        assert response.status_code == 422

    text = _everything_logged(logs)
    assert "textract_start_failed" in text
    for secret in SENSITIVE:
        assert secret not in text
        assert secret not in response.text


def test_the_pypdf_fallback_logs_no_file_name(alice):
    fake_s3 = MagicMock()
    fake_s3.get_object.side_effect = Exception(f"NoSuchKey {FILE_NAME} {RESUME_TEXT}")
    with structlog.testing.capture_logs() as logs:
        with pytest.raises(RuntimeError) as raised:
            from app.services import textract_service

            with patch("app.services.textract_service._get_client", return_value=fake_s3):
                textract_service._extract_via_pypdf(f"uploads/job/uuid/{FILE_NAME}")

    text = _everything_logged(logs)
    assert "pypdf_download_failed" in text
    for secret in SENSITIVE:
        assert secret not in text
        assert secret not in str(raised.value)
