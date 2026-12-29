import boto3
import pytest
from moto import mock_aws
from pydantic import ValidationError

from app.models.jobs import JobCreate, JobUpdate
from app.services import jobs_service
from app.services.auth_service import CurrentUser

ALICE = CurrentUser(sub="alice", groups=("recruiter",))
BOB = CurrentUser(sub="bob", groups=("recruiter",))
ADMIN = CurrentUser(sub="root", groups=("admin",))


@pytest.fixture(autouse=True)
def jobs_table(monkeypatch):
    monkeypatch.setenv("DYNAMODB_JOBS_TABLE", "test-jobs")
    with mock_aws():
        dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
        table = dynamodb.create_table(
            TableName="test-jobs",
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": "job_id", "AttributeType": "S"},
                {"AttributeName": "owner_id", "AttributeType": "S"},
                {"AttributeName": "created_at", "AttributeType": "S"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "owner-index",
                    "KeySchema": [
                        {"AttributeName": "owner_id", "KeyType": "HASH"},
                        {"AttributeName": "created_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        table.wait_until_exists()
        yield table


def _new(user, title="Python developer"):
    return jobs_service.create_job(user, JobCreate(title=title, description="Build APIs"))


class TestModels:
    def test_create_trims_text(self):
        job = JobCreate(title="  Dev  ", description="  Build  ")
        assert (job.title, job.description) == ("Dev", "Build")

    @pytest.mark.parametrize("field", ["title", "description"])
    def test_create_rejects_blank(self, field):
        data = {"title": "t", "description": "d", field: "   "}
        with pytest.raises(ValidationError):
            JobCreate(**data)

    def test_create_rejects_too_long(self):
        with pytest.raises(ValidationError):
            JobCreate(title="x" * 201, description="d")
        with pytest.raises(ValidationError):
            JobCreate(title="t", description="x" * 10_001)

    def test_update_needs_a_change(self):
        with pytest.raises(ValidationError):
            JobUpdate()

    def test_update_rejects_blank(self):
        with pytest.raises(ValidationError):
            JobUpdate(title="  ")

    def test_update_accepts_one_field(self):
        assert JobUpdate(description="new").title is None


class TestCreateAndGet:
    def test_create_sets_owner_and_dates(self):
        job = _new(ALICE)
        assert job["owner_id"] == "alice"
        assert job["created_at"] == job["updated_at"]
        assert jobs_service.get_job(ALICE, job["job_id"]) == job

    def test_owner_can_get(self):
        job = _new(ALICE)
        assert jobs_service.get_job(ALICE, job["job_id"])["title"] == "Python developer"

    def test_other_recruiter_cannot_get(self):
        job = _new(ALICE)
        assert jobs_service.get_job(BOB, job["job_id"]) is None

    def test_admin_can_get_any(self):
        job = _new(ALICE)
        assert jobs_service.get_job(ADMIN, job["job_id"]) is not None

    def test_missing_job_is_none(self):
        assert jobs_service.get_job(ALICE, "nope") is None


class TestList:
    def test_recruiter_sees_only_own_newest_first(self):
        first = _new(ALICE, "first")
        _new(BOB, "bobs")
        second = _new(ALICE, "second")
        titles = [j["title"] for j in jobs_service.list_jobs(ALICE)]
        assert titles == ["second", "first"]
        assert {first["job_id"], second["job_id"]} == {j["job_id"] for j in jobs_service.list_jobs(ALICE)}

    def test_admin_sees_all(self):
        _new(ALICE)
        _new(BOB)
        assert len(jobs_service.list_jobs(ADMIN)) == 2

    def test_recruiter_with_no_jobs_gets_empty_list(self):
        _new(ALICE)
        assert jobs_service.list_jobs(BOB) == []


class TestUpdate:
    def test_owner_updates_title_only(self):
        job = _new(ALICE)
        updated = jobs_service.update_job(ALICE, job["job_id"], JobUpdate(title="New"))
        assert updated["title"] == "New"
        assert updated["description"] == "Build APIs"
        assert updated["updated_at"] >= job["updated_at"]
        assert updated["created_at"] == job["created_at"]

    def test_other_recruiter_cannot_update(self):
        job = _new(ALICE)
        assert jobs_service.update_job(BOB, job["job_id"], JobUpdate(title="Hacked")) is None
        assert jobs_service.get_job(ALICE, job["job_id"])["title"] == "Python developer"

    def test_admin_can_update_any_and_owner_is_kept(self):
        job = _new(ALICE)
        updated = jobs_service.update_job(ADMIN, job["job_id"], JobUpdate(description="By admin"))
        assert updated["description"] == "By admin"
        assert updated["owner_id"] == "alice"

    def test_update_missing_job_does_not_create_it(self):
        assert jobs_service.update_job(ADMIN, "nope", JobUpdate(title="x")) is None
        assert jobs_service.list_jobs(ADMIN) == []


class TestDelete:
    def test_owner_deletes(self):
        job = _new(ALICE)
        assert jobs_service.delete_job(ALICE, job["job_id"]) is True
        assert jobs_service.get_job(ALICE, job["job_id"]) is None

    def test_other_recruiter_cannot_delete(self):
        job = _new(ALICE)
        assert jobs_service.delete_job(BOB, job["job_id"]) is False
        assert jobs_service.get_job(ALICE, job["job_id"]) is not None

    def test_admin_deletes_any(self):
        job = _new(ALICE)
        assert jobs_service.delete_job(ADMIN, job["job_id"]) is True

    def test_delete_missing_is_false(self):
        assert jobs_service.delete_job(ADMIN, "nope") is False
        assert jobs_service.delete_job(ALICE, "nope") is False


def test_other_dynamodb_errors_are_not_hidden(monkeypatch):
    from botocore.exceptions import ClientError

    class Broken:
        def delete_item(self, **kwargs):
            raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException"}}, "DeleteItem")

    monkeypatch.setattr(jobs_service, "_table", lambda: Broken())
    with pytest.raises(ClientError):
        jobs_service.delete_job(ALICE, "x")
