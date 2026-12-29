from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"

    # AWS — use profile-based auth (recommended) or explicit keys
    aws_region: str = "us-east-1"
    aws_profile: str | None = None          # e.g. "resume-analyzer-bedrock"
    aws_access_key_id: str | None = None    # optional — use profile instead
    aws_secret_access_key: str | None = None
    aws_endpoint_url: str | None = None     # LocalStack only

    # S3
    s3_bucket: str = "resume-parser-dev"
    s3_presigned_url_expiry: int = 300

    # Bedrock
    # Converse needs the inference profile ID, not the bare model ID
    bedrock_model_id: str = "us.anthropic.claude-sonnet-4-6"
    bedrock_region: str = "us-east-1"
    bedrock_max_tokens: int = 2000
    bedrock_temperature: float = 0.1
    bedrock_read_timeout: int = 60          # seconds; keep at or below the CloudFront origin timeout (60)
    bedrock_max_attempts: int = 3           # botocore retry attempts
    bedrock_use_tool: bool = True           # forced tool use; False = prompt-and-parse only

    # DynamoDB
    dynamodb_table: str = "resume-analyzer-results"
    dynamodb_jobs_table: str = "resume-analyzer-jobs"
    dynamodb_candidates_table: str = "resume-analyzer-candidates"

    # Cognito (login). Take the values from the Auth stack outputs.
    # With no pool ID set, every protected endpoint answers 401.
    cognito_user_pool_id: str | None = None
    cognito_client_id: str | None = None
    cognito_region: str = "us-east-1"

    @property
    def is_local(self) -> bool:
        return self.aws_endpoint_url is not None


@lru_cache
def get_settings() -> Settings:
    return Settings()
