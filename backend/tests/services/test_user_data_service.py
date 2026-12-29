import boto3
import pytest
from moto import mock_aws

from app.services import user_data_service

BUCKET = "test-bucket"


@pytest.fixture(autouse=True)
def aws(monkeypatch):
    monkeypatch.setenv("DYNAMODB_JOBS_TABLE", "test-jobs")
    monkeypatch.setenv("DYNAMODB_CANDIDATES_TABLE", "test-candidates")
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket=BUCKET)
        db = boto3.resource("dynamodb", region_name="us-east-1")
        jobs = db.create_table(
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
        candidates = db.create_table(
            TableName="test-candidates",
            KeySchema=[
                {"AttributeName": "job_id", "KeyType": "HASH"},
                {"AttributeName": "candidate_id", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "job_id", "AttributeType": "S"},
                {"AttributeName": "candidate_id", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        yield {"jobs": jobs, "candidates": candidates}


def _job(aws, owner, job_id, candidates=2, files=2):
    """Store a job with its candidates and files, the way the API lays them out."""
    aws["jobs"].put_item(Item={"job_id": job_id, "owner_id": owner, "created_at": "2026-01-01"})
    s3 = boto3.client("s3", region_name="us-east-1")
    for i in range(candidates):
        aws["candidates"].put_item(Item={"job_id": job_id, "candidate_id": f"{job_id}-c{i}"})
    for i in range(files):
        s3.put_object(Bucket=BUCKET, Key=f"uploads/{job_id}/u{i}/cv.pdf", Body=b"x")


def _keys():
    s3 = boto3.client("s3", region_name="us-east-1")
    return sorted(o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET).get("Contents", []))


def _count(table):
    return len(table.scan()["Items"])


def test_deletes_files_candidates_and_jobs_and_counts_them(aws):
    _job(aws, "alice", "j1", candidates=2, files=3)
    _job(aws, "alice", "j2", candidates=1, files=1)

    result = user_data_service.delete_user_data("alice")

    assert result == {"files": 4, "candidates": 3, "jobs": 2}
    assert _keys() == []
    assert _count(aws["candidates"]) == 0
    assert _count(aws["jobs"]) == 0


def test_other_users_data_is_untouched(aws):
    _job(aws, "alice", "j1")
    _job(aws, "alice2", "j2")  # a name that starts the same way
    _job(aws, "bob", "j3")
    boto3.client("s3", region_name="us-east-1").put_object(Bucket=BUCKET, Key="uploads/old-uuid/cv.pdf", Body=b"x")

    user_data_service.delete_user_data("alice")

    assert {j["job_id"] for j in aws["jobs"].scan()["Items"]} == {"j2", "j3"}
    assert {c["job_id"] for c in aws["candidates"].scan()["Items"]} == {"j2", "j3"}
    assert all(not k.startswith("uploads/j1/") for k in _keys())
    assert len(_keys()) == 5  # 2 + 2 files of alice2 and bob, plus the old open upload


def test_user_with_nothing_gets_zeros(aws):
    _job(aws, "bob", "j1")
    assert user_data_service.delete_user_data("nobody") == {"files": 0, "candidates": 0, "jobs": 0}
    assert _count(aws["jobs"]) == 1


def test_running_twice_is_safe(aws):
    _job(aws, "alice", "j1")
    user_data_service.delete_user_data("alice")
    assert user_data_service.delete_user_data("alice") == {"files": 0, "candidates": 0, "jobs": 0}


def test_files_are_deleted_across_s3_pages(aws, monkeypatch):
    monkeypatch.setattr(user_data_service, "_S3_BATCH", 2)
    _job(aws, "alice", "j1", candidates=0, files=5)
    assert user_data_service.delete_user_data("alice")["files"] == 5
    assert _keys() == []


def test_rows_are_deleted_across_dynamodb_pages(aws, monkeypatch):
    for n in range(3):
        _job(aws, "alice", f"j{n}", candidates=3, files=0)

    class OneItemPages:
        def __init__(self, table):
            self.table = table

        def query(self, **kwargs):
            return self.table.query(Limit=1, **kwargs)

        def __getattr__(self, name):
            return getattr(self.table, name)

    real = user_data_service._get_table
    monkeypatch.setattr(user_data_service, "_get_table", lambda name: OneItemPages(real(name)))

    assert user_data_service.delete_user_data("alice") == {"files": 0, "candidates": 9, "jobs": 3}
    assert _count(aws["candidates"]) == 0
    assert _count(aws["jobs"]) == 0


@pytest.mark.parametrize("bad", ["", "a/b", "/", "../x"])
def test_invalid_user_ids_are_refused_before_anything_is_deleted(aws, bad):
    _job(aws, "alice", "j1")
    with pytest.raises(ValueError):
        user_data_service.delete_user_data(bad)
    assert len(_keys()) == 2
    assert _count(aws["jobs"]) == 1


def test_delete_job_contents_removes_only_that_jobs_files_and_candidates(aws):
    _job(aws, "alice", "j1", candidates=2, files=3)
    _job(aws, "alice", "j2", candidates=1, files=1)
    job = aws["jobs"].get_item(Key={"job_id": "j1"})["Item"]

    assert user_data_service.delete_job_contents(job) == {"files": 3, "candidates": 2}

    assert all("/j1/" not in key for key in _keys())
    assert len(_keys()) == 1
    assert _count(aws["candidates"]) == 1
    assert _count(aws["jobs"]) == 2  # the job rows are the caller's to remove


@pytest.mark.parametrize("job", [{"job_id": ""}, {"job_id": "x/.."}])
def test_delete_job_contents_refuses_odd_ids(aws, job):
    with pytest.raises(ValueError):
        user_data_service.delete_job_contents(job)


def test_reassign_updates_jobs_and_candidate_rows(aws):
    _job(aws, "alice", "j1", candidates=2)
    _job(aws, "bob", "j2")

    assert user_data_service.reassign_jobs("alice", "carol") == 1

    assert aws["jobs"].get_item(Key={"job_id": "j1"})["Item"]["owner_id"] == "carol"
    assert aws["jobs"].get_item(Key={"job_id": "j2"})["Item"]["owner_id"] == "bob"
    rows = [c for c in aws["candidates"].scan()["Items"] if c["job_id"] == "j1"]
    assert len(rows) == 2 and all(r["owner_id"] == "carol" for r in rows)
    assert len(_keys()) == 4  # files stay


@pytest.mark.parametrize("to", ["", "a/b", "alice"])
def test_reassign_refuses_odd_targets(aws, to):
    _job(aws, "alice", "j1")
    with pytest.raises(ValueError):
        user_data_service.reassign_jobs("alice", to)
    assert aws["jobs"].get_item(Key={"job_id": "j1"})["Item"]["owner_id"] == "alice"


def test_count_user_data_matches_delete_and_removes_nothing(aws):
    _job(aws, "alice", "j1", candidates=2, files=3)
    _job(aws, "alice", "j2", candidates=1, files=1)
    _job(aws, "bob", "j3")

    counted = user_data_service.count_user_data("alice")

    assert counted == {"files": 4, "candidates": 3, "jobs": 2}
    assert len(_keys()) == 6 and _count(aws["jobs"]) == 3
    assert user_data_service.delete_user_data("alice") == counted
