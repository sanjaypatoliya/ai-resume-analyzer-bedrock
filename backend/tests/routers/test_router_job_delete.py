"""DELETE /jobs/{id} removes the job's candidates and resume files too."""
from unittest.mock import patch

import boto3
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
URL = "/api/v1/jobs"
BODY = {"title": "Python developer", "description": "Build APIs"}

pytestmark = pytest.mark.usefixtures("uploads_bucket")


@pytest.fixture
def alice(make_headers):
    return make_headers("alice", ["recruiter"])


@pytest.fixture
def bob(make_headers):
    return make_headers("bob", ["recruiter"])


@pytest.fixture
def admin(make_headers):
    return make_headers("root", ["admin"])


def _job(headers) -> str:
    return client.post(URL, json=BODY, headers=headers).json()["job_id"]


def _put_file(owner: str, job_id: str, name: str) -> str:
    key = f"uploads/{owner}/{job_id}/uuid/{name}"
    boto3.client("s3", region_name="us-east-1").put_object(Bucket="test-bucket", Key=key, Body=b"pdf")
    return key


def _add_candidate(table, job_id: str, name: str) -> None:
    table.put_item(Item={"job_id": job_id, "candidate_id": name, "overall_score": 50})


def _keys() -> list[str]:
    page = boto3.client("s3", region_name="us-east-1").list_objects_v2(Bucket="test-bucket")
    return sorted(o["Key"] for o in page.get("Contents", []))


def test_deleting_a_job_removes_its_files_and_candidates(alice, candidates_table):
    job_id = _job(alice)
    _put_file("alice", job_id, "a.pdf")
    _put_file("alice", job_id, "b.pdf")
    _add_candidate(candidates_table, job_id, "c1")
    _add_candidate(candidates_table, job_id, "c2")

    assert client.delete(f"{URL}/{job_id}", headers=alice).status_code == 204

    assert _keys() == []
    assert candidates_table.scan()["Items"] == []
    assert client.get(f"{URL}/{job_id}", headers=alice).status_code == 404


def test_other_jobs_and_other_users_files_are_left_alone(alice, bob, candidates_table):
    doomed = _job(alice)
    kept = _job(alice)
    bobs = _job(bob)
    _put_file("alice", doomed, "a.pdf")
    keep_key = _put_file("alice", kept, "b.pdf")
    bob_key = _put_file("bob", bobs, "c.pdf")
    # a job id that merely starts with the same characters must not match
    longer_key = _put_file("alice", f"{doomed}-2", "d.pdf")
    _add_candidate(candidates_table, doomed, "c1")
    _add_candidate(candidates_table, kept, "c2")
    _add_candidate(candidates_table, bobs, "c3")

    assert client.delete(f"{URL}/{doomed}", headers=alice).status_code == 204

    assert _keys() == sorted([keep_key, bob_key, longer_key])
    assert {i["candidate_id"] for i in candidates_table.scan()["Items"]} == {"c2", "c3"}
    assert client.get(f"{URL}/{kept}", headers=alice).status_code == 200


def test_someone_elses_job_is_404_and_nothing_is_deleted(alice, bob, candidates_table):
    job_id = _job(alice)
    key = _put_file("alice", job_id, "a.pdf")
    _add_candidate(candidates_table, job_id, "c1")

    assert client.delete(f"{URL}/{job_id}", headers=bob).status_code == 404

    assert _keys() == [key]
    assert len(candidates_table.scan()["Items"]) == 1
    assert client.get(f"{URL}/{job_id}", headers=alice).status_code == 200


def test_admin_deleting_a_recruiters_job_removes_the_recruiters_files(alice, admin, candidates_table):
    job_id = _job(alice)
    _put_file("alice", job_id, "a.pdf")
    _add_candidate(candidates_table, job_id, "c1")

    assert client.delete(f"{URL}/{job_id}", headers=admin).status_code == 204

    assert _keys() == []
    assert candidates_table.scan()["Items"] == []


def test_a_job_with_nothing_attached_still_deletes(alice):
    job_id = _job(alice)
    assert client.delete(f"{URL}/{job_id}", headers=alice).status_code == 204


def test_second_delete_is_404(alice):
    job_id = _job(alice)
    client.delete(f"{URL}/{job_id}", headers=alice)
    assert client.delete(f"{URL}/{job_id}", headers=alice).status_code == 404


def test_a_failure_while_deleting_keeps_the_job_so_it_can_be_retried(alice, candidates_table):
    job_id = _job(alice)
    key = _put_file("alice", job_id, "a.pdf")
    _add_candidate(candidates_table, job_id, "c1")

    broken = TestClient(app, raise_server_exceptions=False)
    with patch("app.services.user_data_service._delete_candidates", side_effect=RuntimeError("boom")):
        assert broken.delete(f"{URL}/{job_id}", headers=alice).status_code == 500
    # the files went first, the job row is still there
    assert client.get(f"{URL}/{job_id}", headers=alice).status_code == 200
    assert len(candidates_table.scan()["Items"]) == 1
    assert key not in _keys()

    # running it again finishes the job
    assert client.delete(f"{URL}/{job_id}", headers=alice).status_code == 204
    assert candidates_table.scan()["Items"] == []
    assert client.get(f"{URL}/{job_id}", headers=alice).status_code == 404
