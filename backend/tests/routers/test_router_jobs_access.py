"""Who may see and change which job. Goes through the real routes and the real token check."""
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
URL = "/api/v1/jobs"

# Deleting a job also touches the candidates table and the bucket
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


def _create(headers, title="Alice's job"):
    response = client.post(URL, json={"title": title, "description": "Build APIs"}, headers=headers)
    assert response.status_code == 201
    return response.json()["job_id"]


def test_recruiter_list_never_contains_another_recruiters_jobs(alice, bob):
    alice_job = _create(alice, "alice")
    bob_job = _create(bob, "bob")
    assert [j["job_id"] for j in client.get(URL, headers=alice).json()] == [alice_job]
    assert [j["job_id"] for j in client.get(URL, headers=bob).json()] == [bob_job]


def test_recruiter_cannot_read_another_recruiters_job(alice, bob):
    job_id = _create(alice)
    assert client.get(f"{URL}/{job_id}", headers=bob).status_code == 404


def test_recruiter_cannot_edit_another_recruiters_job(alice, bob):
    job_id = _create(alice)
    response = client.patch(f"{URL}/{job_id}", json={"title": "Hacked"}, headers=bob)
    assert response.status_code == 404
    assert client.get(f"{URL}/{job_id}", headers=alice).json()["title"] == "Alice's job"


def test_recruiter_cannot_delete_another_recruiters_job(alice, bob):
    job_id = _create(alice)
    assert client.delete(f"{URL}/{job_id}", headers=bob).status_code == 404
    assert client.get(f"{URL}/{job_id}", headers=alice).status_code == 200


def test_other_recruiters_job_looks_the_same_as_a_missing_one(alice, bob):
    job_id = _create(alice)
    theirs = client.get(f"{URL}/{job_id}", headers=bob)
    missing = client.get(f"{URL}/does-not-exist", headers=bob)
    assert (theirs.status_code, theirs.json()) == (missing.status_code, missing.json())


def test_recruiter_cannot_take_over_a_job_with_owner_id_in_a_patch(alice, bob):
    job_id = _create(alice)
    client.patch(f"{URL}/{job_id}", json={"title": "Mine now", "owner_id": "bob"}, headers=bob)
    job = client.get(f"{URL}/{job_id}", headers=alice).json()
    assert job["owner_id"] == "alice"
    assert job["title"] == "Alice's job"


def test_owner_id_in_own_patch_is_ignored(alice):
    job_id = _create(alice)
    response = client.patch(f"{URL}/{job_id}", json={"title": "New", "owner_id": "bob"}, headers=alice)
    assert response.status_code == 200
    assert response.json()["owner_id"] == "alice"


def test_admin_sees_every_recruiters_jobs(alice, bob, admin):
    a, b = _create(alice, "a"), _create(bob, "b")
    assert {j["job_id"] for j in client.get(URL, headers=admin).json()} == {a, b}


def test_admin_can_read_edit_and_delete_any_job_and_owner_stays(alice, admin):
    job_id = _create(alice)
    assert client.get(f"{URL}/{job_id}", headers=admin).status_code == 200
    edited = client.patch(f"{URL}/{job_id}", json={"description": "By admin"}, headers=admin)
    assert edited.status_code == 200
    assert edited.json()["owner_id"] == "alice"
    assert client.delete(f"{URL}/{job_id}", headers=admin).status_code == 204
    assert client.get(f"{URL}/{job_id}", headers=alice).status_code == 404


def test_admin_job_belongs_to_the_admin(admin, alice):
    job_id = _create(admin, "admins")
    assert client.get(f"{URL}/{job_id}", headers=alice).status_code == 404


def test_user_in_both_groups_is_treated_as_admin(make_headers, alice):
    job_id = _create(alice)
    both = make_headers("carol", ["recruiter", "admin"])
    assert client.get(f"{URL}/{job_id}", headers=both).status_code == 200
