import json
import uuid
from datetime import datetime, timezone

import boto3
import structlog
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import get_settings

logger = structlog.get_logger(__name__)


def _get_client(  # type: ignore[no-untyped-def]
    service: str,
    region: str | None = None,
    config: Config | None = None,
):
    """Build a boto3 client for `service`.

    `region` overrides `aws_region` (for example Bedrock's own region) and `config`
    sets botocore options such as timeouts and retries. Both are optional, so existing
    callers get the same client as before.
    """
    settings = get_settings()
    region_name = region or settings.aws_region

    # Use named profile if set, otherwise fall back to explicit keys or env defaults
    if settings.aws_profile:
        session = boto3.Session(profile_name=settings.aws_profile, region_name=region_name)
        kwargs = {"endpoint_url": settings.aws_endpoint_url} if settings.aws_endpoint_url else {}
        if config:
            kwargs["config"] = config
        return session.client(service, **kwargs)

    kwargs = {"region_name": region_name}
    if settings.aws_access_key_id:
        kwargs["aws_access_key_id"] = settings.aws_access_key_id
        kwargs["aws_secret_access_key"] = settings.aws_secret_access_key
    if settings.aws_endpoint_url:
        kwargs["endpoint_url"] = settings.aws_endpoint_url
    if config:
        kwargs["config"] = config
    return boto3.client(service, **kwargs)


def log_key(key: str) -> str:
    """An S3 key for log lines: everything but the file name, which can hold a person's name."""
    return key.rsplit("/", 1)[0] if "/" in key else ""


def generate_presigned_upload_url(file_name: str, prefix: str = "uploads") -> dict[str, str]:
    """Generate a presigned POST URL for direct browser-to-S3 upload.

    The key is `{prefix}/{uuid}/{file_name}`. The default prefix keeps the old key shape.
    """
    settings = get_settings()
    s3 = _get_client("s3")

    key = f"{prefix}/{uuid.uuid4()}/{file_name}"

    presigned = s3.generate_presigned_post(
        Bucket=settings.s3_bucket,
        Key=key,
        Fields={"Content-Type": "application/pdf"},
        Conditions=[
            {"Content-Type": "application/pdf"},
            ["content-length-range", 1, 10 * 1024 * 1024],  # max 10MB
        ],
        ExpiresIn=settings.s3_presigned_url_expiry,
    )

    logger.info("presigned_url_generated", key=log_key(key))
    return {
        "upload_url": presigned["url"],
        "upload_fields": presigned["fields"],
        "s3_key": key,
    }


def generate_presigned_download_url(key: str) -> str:
    """A short-lived link that shows one stored PDF in the browser. The URL is never logged."""
    settings = get_settings()
    # Signature V4: the old default signs with V2, which newer regions and KMS-encrypted objects refuse.
    s3 = _get_client("s3", config=Config(signature_version="s3v4"))
    url: str = s3.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": settings.s3_bucket,
            "Key": key,
            "ResponseContentType": "application/pdf",
            "ResponseContentDisposition": "inline",
        },
        ExpiresIn=settings.s3_presigned_url_expiry,
    )
    logger.info("presigned_download_generated", key=log_key(key))
    return url


def object_exists(key: str) -> bool:
    """Check whether an object exists in S3."""
    settings = get_settings()
    s3 = _get_client("s3")
    try:
        s3.head_object(Bucket=settings.s3_bucket, Key=key)
        return True
    except ClientError:
        return False


def delete_object(key: str) -> None:
    """Delete one object. Deleting a key that is already gone is not an error."""
    _get_client("s3").delete_object(Bucket=get_settings().s3_bucket, Key=key)


def save_result(result_id: str, data: dict) -> None:  # type: ignore[type-arg]
    """Persist analysis result JSON to S3."""
    settings = get_settings()
    s3 = _get_client("s3")
    s3.put_object(
        Bucket=settings.s3_bucket,
        Key=f"results/{result_id}.json",
        Body=json.dumps(data, default=str),
        ContentType="application/json",
    )
    logger.info("result_saved", result_id=result_id)


def load_result(result_id: str) -> dict | None:  # type: ignore[type-arg]
    """Load analysis result JSON from S3."""
    settings = get_settings()
    s3 = _get_client("s3")
    try:
        response = s3.get_object(
            Bucket=settings.s3_bucket,
            Key=f"results/{result_id}.json",
        )
        return json.loads(response["Body"].read())
    except ClientError:
        return None


def list_results(limit: int = 10) -> list[dict]:  # type: ignore[type-arg]
    """List recent analysis results from S3."""
    settings = get_settings()
    s3 = _get_client("s3")

    response = s3.list_objects_v2(
        Bucket=settings.s3_bucket,
        Prefix="results/",
        MaxKeys=limit,
    )

    items = []
    for obj in sorted(
        response.get("Contents", []),
        key=lambda x: x["LastModified"],
        reverse=True,
    )[:limit]:
        result_id = obj["Key"].replace("results/", "").replace(".json", "")
        data = load_result(result_id)
        if data:
            items.append({
                "id": result_id,
                "file_name": data.get("file_name", "unknown"),
                "overall_score": data.get("overall_score", 0),
                "created_at": data.get("created_at", datetime.now(timezone.utc).isoformat()),
            })

    return items
