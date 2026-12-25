import boto3

from app.config import get_settings


def _get_table(table_name: str | None = None):
    """A DynamoDB table by name (the configured table when none is given)."""
    settings = get_settings()
    if settings.aws_profile:
        session = boto3.Session(profile_name=settings.aws_profile, region_name=settings.aws_region)
        resource = session.resource("dynamodb")
    else:
        resource = boto3.resource("dynamodb", region_name=settings.aws_region)
    return resource.Table(table_name or settings.dynamodb_table)
