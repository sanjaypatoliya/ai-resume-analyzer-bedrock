"""GET /jobs/{job_id}/candidates: the ranked list and who may read it."""
from unittest.mock import patch

import boto3
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import candidates_service

client = TestClient(app)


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
    return client.post("/api/v1/jobs", json={"title": "Dev", "description": "Python"}, headers=headers).json()["job_id"]


def _candidate(headers, job_id, name, score):
    """Upload and analyse one resume that scores `score`. Returns the candidate id."""
    upload = client.post(f"/api/v1/jobs/{job_id}/upload", json={"file_names": [name]}, headers=headers)
    key = upload.json()["uploads"][0]["s3_key"]
    boto3.client("s3", region_name="us-east-1").put_object(Bucket="test-bucket", Key=key, Body=b"pdf")
    analysis = {
        "overall_score": score,
        "categories": [{"name": "Skills Match", "score": score, "rationale": "r"}],
        "skills": [],
        "experience": [],
        "education": [],
        "suggestions": [],
    }
    with patch("app.services.analysis_service.extract_text", return_value="t"), \
         patch("app.services.analysis_service.analyze_resume", return_value=analysis):
        response = client.post(f"/api/v1/jobs/{job_id}/candidates", json={"s3_key": key}, headers=headers)
    assert response.status_code == 200
    return response.json()["candidate_id"]


def _list(job_id, headers):
    return client.get(f"/api/v1/jobs/{job_id}/candidates", headers=headers)


def test_empty_job_gives_an_empty_list(alice):
    response = _list(_job(alice), alice)
    assert response.status_code == 200
    assert response.json() == []


def test_ranked_by_score_highest_first(alice):
    job_id = _job(alice)
    mid = _candidate(alice, job_id, "mid.pdf", 60)
    top = _candidate(alice, job_id, "top.pdf", 90)
    low = _candidate(alice, job_id, "low.pdf", 30)

    assert [c["candidate_id"] for c in _list(job_id, alice).json()] == [top, mid, low]


def test_equal_scores_are_newest_first(alice):
    job_id = _job(alice)
    first = _candidate(alice, job_id, "first.pdf", 70)
    second = _candidate(alice, job_id, "second.pdf", 70)
    third = _candidate(alice, job_id, "third.pdf", 70)

    assert [c["candidate_id"] for c in _list(job_id, alice).json()] == [third, second, first]


def test_items_carry_the_full_candidate(alice):
    job_id = _job(alice)
    _candidate(alice, job_id, "cv.pdf", 75)
    (item,) = _list(job_id, alice).json()
    assert item["file_name"] == "cv.pdf"
    assert item["overall_score"] == 75
    assert item["status"] == "done"
    assert item["categories"][0]["score"] == 75
    assert item["candidate_name"] is None


def test_list_only_has_this_jobs_candidates(alice):
    job_a = _job(alice)
    job_b = _job(alice)
    in_a = _candidate(alice, job_a, "a.pdf", 50)
    in_b = _candidate(alice, job_b, "b.pdf", 80)

    assert [c["candidate_id"] for c in _list(job_a, alice).json()] == [in_a]
    assert [c["candidate_id"] for c in _list(job_b, alice).json()] == [in_b]


def test_recruiter_cannot_list_another_recruiters_job(alice, bob):
    job_id = _job(alice)
    _candidate(alice, job_id, "cv.pdf", 50)
    assert _list(job_id, bob).status_code == 404


def test_admin_can_list_any_job(alice, admin):
    job_id = _job(alice)
    cid = _candidate(alice, job_id, "cv.pdf", 50)
    assert [c["candidate_id"] for c in _list(job_id, admin).json()] == [cid]


def test_unknown_job_is_404(alice):
    assert _list("no-such-job", alice).status_code == 404


def test_requires_a_token_and_a_group(alice, make_headers):
    job_id = _job(alice)
    assert client.get(f"/api/v1/jobs/{job_id}/candidates").status_code == 401
    assert _list(job_id, make_headers("carol", [])).status_code == 403


def test_list_follows_pagination(alice):
    job_id = _job(alice)
    for i in range(5):
        _candidate(alice, job_id, f"{i}.pdf", 10 * i)
    calls = []
    real_table = candidates_service._table

    class Paged:
        def __init__(self, table):
            self.table = table

        def query(self, **kwargs):
            calls.append(kwargs)
            return self.table.query(Limit=1, **kwargs)

    with patch.object(candidates_service, "_table", lambda: Paged(real_table())):
        scores = [c["overall_score"] for c in _list(job_id, alice).json()]

    assert scores == [40, 30, 20, 10, 0]
    assert len(calls) == 5
