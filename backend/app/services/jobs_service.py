import uuid
from datetime import UTC, datetime

import structlog
from boto3.dynamodb.conditions import Key  # type: ignore[import-untyped]
from botocore.exceptions import ClientError  # type: ignore[import-untyped]

from app.auth import ADMIN
from app.config import get_settings
from app.models.jobs import JobCreate, JobUpdate
from app.services.auth_service import CurrentUser
from app.services.dynamodb_service import _get_table

logger = structlog.get_logger(__name__)

OWNER_INDEX = "owner-index"


def _table():
    return _get_table(get_settings().dynamodb_jobs_table)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _is_admin(user: CurrentUser) -> bool:
    return ADMIN in user.groups


def _owner_condition(user: CurrentUser) -> tuple[str, dict]:
    """Condition for a write. Admins may touch any existing job; others only their own."""
    if _is_admin(user):
        return "attribute_exists(job_id)", {}
    return "attribute_exists(job_id) AND owner_id = :owner", {":owner": user.sub}


def create_job(user: CurrentUser, data: JobCreate) -> dict:
    now = _now()
    item = {
        "job_id": str(uuid.uuid4()),
        "owner_id": user.sub,
        "title": data.title,
        "description": data.description,
        "created_at": now,
        "updated_at": now,
    }
    _table().put_item(Item=item)
    logger.info("job_created", job_id=item["job_id"])
    return item


def get_job(user: CurrentUser, job_id: str) -> dict | None:
    """Return the job, or None if it does not exist or belongs to someone else."""
    item = _table().get_item(Key={"job_id": job_id}).get("Item")
    if item is None or (not _is_admin(user) and item["owner_id"] != user.sub):
        return None
    return item


def list_jobs(user: CurrentUser) -> list[dict]:
    """Newest first. Recruiters get their own jobs (a query); admins get every job."""
    table = _table()
    items: list[dict] = []
    kwargs: dict = {}
    if not _is_admin(user):
        kwargs = {"IndexName": OWNER_INDEX, "KeyConditionExpression": Key("owner_id").eq(user.sub), "ScanIndexForward": False}
    while True:
        response = table.scan(**kwargs) if _is_admin(user) else table.query(**kwargs)
        items.extend(response.get("Items", []))
        last = response.get("LastEvaluatedKey")
        if not last:
            break
        kwargs["ExclusiveStartKey"] = last
    items.sort(key=lambda j: j["created_at"], reverse=True)
    return items


def update_job(user: CurrentUser, job_id: str, changes: JobUpdate) -> dict | None:
    """Change title and/or description. None if missing or not the caller's."""
    fields = changes.model_dump(exclude_none=True)
    fields["updated_at"] = _now()
    condition, values = _owner_condition(user)
    names = {f"#{k}": k for k in fields}
    values = {**values, **{f":{k}": v for k, v in fields.items()}}
    expression = "SET " + ", ".join(f"#{k} = :{k}" for k in fields)
    try:
        response = _table().update_item(
            Key={"job_id": job_id},
            UpdateExpression=expression,
            ConditionExpression=condition,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return None
        raise
    logger.info("job_updated", job_id=job_id)
    return response["Attributes"]


def delete_job(user: CurrentUser, job_id: str) -> bool:
    """Delete the job row. False if missing or not the caller's."""
    condition, values = _owner_condition(user)
    kwargs: dict = {"Key": {"job_id": job_id}, "ConditionExpression": condition}
    if values:
        kwargs["ExpressionAttributeValues"] = values
    try:
        _table().delete_item(**kwargs)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise
    logger.info("job_deleted", job_id=job_id)
    return True
