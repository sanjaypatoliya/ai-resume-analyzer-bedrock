import uuid
from datetime import UTC, datetime

import structlog
from boto3.dynamodb.conditions import Key  # type: ignore[import-untyped]
from botocore.exceptions import ClientError  # type: ignore[import-untyped]

from app.config import get_settings
from app.services import analysis_service, s3_service
from app.services.dynamodb_service import _get_table

logger = structlog.get_logger(__name__)

STATUS_DONE = "done"


def _table():
    return _get_table(get_settings().dynamodb_candidates_table)


def candidate_id_for(s3_key: str) -> str:
    """One candidate per uploaded file: the id comes from the key, so a repeat call finds the row."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, s3_key))


def get_candidate(job_id: str, candidate_id: str) -> dict | None:
    return _table().get_item(Key={"job_id": job_id, "candidate_id": candidate_id}).get("Item")


def list_candidates(job_id: str) -> list[dict]:
    """A job's candidates, best score first. Equal scores: newest first."""
    table = _table()
    items: list[dict] = []
    kwargs: dict = {"KeyConditionExpression": Key("job_id").eq(job_id)}
    while True:
        response = table.query(**kwargs)
        items.extend(response.get("Items", []))
        last = response.get("LastEvaluatedKey")
        if not last:
            break
        kwargs["ExclusiveStartKey"] = last
    items.sort(key=lambda c: c["created_at"], reverse=True)  # stable: newest first among ties
    items.sort(key=lambda c: c["overall_score"], reverse=True)
    return items


def resume_url(job: dict, candidate_id: str) -> str | None:
    """A short-lived link to the candidate's resume PDF, or None if there is no such file.

    Only a key under this job's prefix is signed, and only if the file is still in S3.
    """
    row = get_candidate(job["job_id"], candidate_id)
    if row is None:
        return None
    key = row.get("s3_key", "")
    if not key.startswith(f"uploads/{job['job_id']}/") or not s3_service.object_exists(key):
        return None
    return s3_service.generate_presigned_download_url(key)


def delete_candidate(job: dict, candidate_id: str) -> bool:
    """Delete one candidate's resume file, then the row. False if the job has no such candidate.

    The file goes first, so a failure leaves the row and the call can be repeated. Only the key
    stored on the row is deleted, and only if it sits under this job's prefix.
    """
    row = get_candidate(job["job_id"], candidate_id)
    if row is None:
        return False
    key = row.get("s3_key", "")
    if key.startswith(f"uploads/{job['job_id']}/"):
        s3_service.delete_object(key)
    _table().delete_item(Key={"job_id": job["job_id"], "candidate_id": candidate_id})
    logger.info("candidate_deleted", job_id=job["job_id"], candidate_id=candidate_id)
    return True


def analyze_candidate(job: dict, s3_key: str) -> dict:
    """Analyse an uploaded resume against the job and store the candidate.

    The caller has checked that `s3_key` belongs to this job. Calling again with the same key
    returns the stored candidate without another Bedrock call.
    """
    job_id = job["job_id"]
    candidate_id = candidate_id_for(s3_key)

    existing = get_candidate(job_id, candidate_id)
    if existing is not None:
        logger.info("candidate_exists", job_id=job_id, candidate_id=candidate_id)
        return existing

    analysis = analysis_service.analyze_file(s3_key, job["description"])
    item = {
        "job_id": job_id,
        "candidate_id": candidate_id,
        "owner_id": job["owner_id"],
        "s3_key": s3_key,
        "file_name": s3_key.split("/")[-1],
        "status": STATUS_DONE,
        "created_at": datetime.now(UTC).isoformat(),
        **analysis,
    }
    try:
        _table().put_item(Item=item, ConditionExpression="attribute_not_exists(candidate_id)")
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
        # A parallel request for the same file stored its row first: keep that one
        stored = get_candidate(job_id, candidate_id)
        if stored is not None:
            return stored
        raise

    logger.info("candidate_saved", job_id=job_id, candidate_id=candidate_id, score=item["overall_score"])
    return item
