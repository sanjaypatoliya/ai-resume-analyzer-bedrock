"""POST /jobs/{job_id}/upload: who may get upload URLs, and what the keys look like."""
import boto3
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def bucket(jobs_table):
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
    response = client.post("/api/v1/jobs", json={"title": "Dev", "description": "Python"}, headers=headers)
    return response.json()["job_id"]


def _upload(job_id, files, headers):
    return client.post(f"/api/v1/jobs/{job_id}/upload", json={"file_names": files}, headers=headers)


def test_returns_one_upload_per_file(alice):
    job_id = _job(alice)
    response = _upload(job_id, ["a.pdf", "b.PDF"], alice)
    assert response.status_code == 200
    uploads = response.json()["uploads"]
    assert [u["file_name"] for u in uploads] == ["a.pdf", "b.PDF"]
    for upload in uploads:
        assert upload["upload_url"]
        assert upload["expires_in"] == 300
        assert upload["upload_fields"]["key"] == upload["s3_key"]


def test_key_has_owner_job_uuid_and_file(alice):
    job_id = _job(alice)
    key = _upload(job_id, ["cv.pdf"], alice).json()["uploads"][0]["s3_key"]
    prefix, owner, job, unique, name = key.split("/")
    assert (prefix, owner, job, name) == ("uploads", "alice", job_id, "cv.pdf")
    assert unique


def test_same_file_name_twice_gets_different_keys(alice):
    job_id = _job(alice)
    uploads = _upload(job_id, ["cv.pdf", "cv.pdf"], alice).json()["uploads"]
    assert uploads[0]["s3_key"] != uploads[1]["s3_key"]


def test_admin_upload_uses_the_jobs_owner(alice, admin):
    job_id = _job(alice)
    key = _upload(job_id, ["cv.pdf"], admin).json()["uploads"][0]["s3_key"]
    assert key.startswith(f"uploads/alice/{job_id}/")


@pytest.mark.parametrize(
    "name", ["../../x.pdf", "a/b/x.pdf", "..\\..\\x.pdf", "C:\\tmp\\x.pdf", "/etc/x.pdf"]
)
def test_path_parts_in_file_names_are_dropped(alice, name):
    job_id = _job(alice)
    key = _upload(job_id, [name], alice).json()["uploads"][0]["s3_key"]
    assert len(key.split("/")) == 5
    assert key.endswith("/x.pdf")
    assert ".." not in key


def test_another_recruiters_job_is_404(alice, bob):
    job_id = _job(alice)
    assert _upload(job_id, ["cv.pdf"], bob).status_code == 404


def test_unknown_job_is_404(alice):
    assert _upload("no-such-job", ["cv.pdf"], alice).status_code == 404


def test_requires_a_token(alice):
    job_id = _job(alice)
    assert client.post(f"/api/v1/jobs/{job_id}/upload", json={"file_names": ["a.pdf"]}).status_code == 401


def test_user_without_a_group_gets_403(alice, make_headers):
    job_id = _job(alice)
    assert _upload(job_id, ["a.pdf"], make_headers("carol", [])).status_code == 403


@pytest.mark.parametrize(
    "files", [[], ["a.txt"], ["a.docx"], [""], ["/"], ["x" * 200 + ".pdf"], ["a.pdf"] * 11, "a.pdf"]
)
def test_bad_file_lists_are_422(alice, files):
    job_id = _job(alice)
    assert _upload(job_id, files, alice).status_code == 422


def test_ten_files_are_allowed(alice):
    job_id = _job(alice)
    response = _upload(job_id, [f"{i}.pdf" for i in range(10)], alice)
    assert response.status_code == 200
    assert len(response.json()["uploads"]) == 10
