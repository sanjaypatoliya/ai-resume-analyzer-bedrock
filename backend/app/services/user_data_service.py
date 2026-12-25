import structlog
from boto3.dynamodb.conditions import Key  # type: ignore[import-untyped]

from app.config import get_settings
from app.services.dynamodb_service import _get_table
from app.services.jobs_service import OWNER_INDEX
from app.services.s3_service import _get_client

logger = structlog.get_logger(__name__)

# S3 lists and deletes up to 1000 keys per call
_S3_BATCH = 1000


def _query_all(table, **kwargs) -> list[dict]:  # type: ignore[no-untyped-def]
    items: list[dict] = []
    while True:
        response = table.query(**kwargs)
        items.extend(response.get("Items", []))
        last = response.get("LastEvaluatedKey")
        if not last:
            return items
        kwargs["ExclusiveStartKey"] = last


def _delete_prefix(prefix: str) -> int:
    """Delete every object under a prefix. Prefixes end in a slash so `alice/` does not match `alice2/`."""
    settings = get_settings()
    s3 = _get_client("s3")
    deleted = 0
    token: str | None = None
    while True:
        kwargs = {"Bucket": settings.s3_bucket, "Prefix": prefix, "MaxKeys": _S3_BATCH}
        if token:
            kwargs["ContinuationToken"] = token
        page = s3.list_objects_v2(**kwargs)
        keys = [{"Key": obj["Key"]} for obj in page.get("Contents", [])]
        if keys:
            s3.delete_objects(Bucket=settings.s3_bucket, Delete={"Objects": keys, "Quiet": True})
            deleted += len(keys)
        if not page.get("IsTruncated"):
            return deleted
        token = page["NextContinuationToken"]


def _delete_files(user_id: str) -> int:
    return _delete_prefix(f"uploads/{user_id}/")


def _delete_candidates(job_id: str) -> int:
    table = _get_table(get_settings().dynamodb_candidates_table)
    rows = _query_all(table, KeyConditionExpression=Key("job_id").eq(job_id))
    with table.batch_writer() as batch:
        for row in rows:
            batch.delete_item(Key={"job_id": row["job_id"], "candidate_id": row["candidate_id"]})
    return len(rows)


def delete_job_contents(job: dict) -> dict[str, int]:
    """Delete a job's resume files and candidate rows. The job row itself is left to the caller,
    who removes it last so a failure part way can be run again. Safe to run again."""
    owner_id, job_id = job["owner_id"], job["job_id"]
    if not owner_id or not job_id or "/" in owner_id or "/" in job_id:
        raise ValueError("Not a valid job")
    files = _delete_prefix(f"uploads/{owner_id}/{job_id}/")
    candidates = _delete_candidates(job_id)
    logger.info("job_contents_deleted", job_id=job_id, files=files, candidates=candidates)
    return {"files": files, "candidates": candidates}


def delete_user_data(user_id: str) -> dict[str, int]:
    """Delete everything a user owns: uploaded files, then candidates, then jobs.

    Jobs go last, so a failure part way leaves the jobs to find the rest on a second run.
    Returns how many files, candidates and jobs were removed. Safe to run again.
    """
    if not user_id or "/" in user_id:
        raise ValueError("Not a valid user id")

    settings = get_settings()
    jobs_table = _get_table(settings.dynamodb_jobs_table)

    jobs = _query_all(
        jobs_table, IndexName=OWNER_INDEX, KeyConditionExpression=Key("owner_id").eq(user_id)
    )

    files = _delete_files(user_id)

    candidates = sum(_delete_candidates(job["job_id"]) for job in jobs)

    with jobs_table.batch_writer() as batch:
        for job in jobs:
            batch.delete_item(Key={"job_id": job["job_id"]})

    logger.info("user_data_deleted", user_id=user_id, files=files, candidates=candidates, jobs=len(jobs))
    return {"files": files, "candidates": candidates, "jobs": len(jobs)}
