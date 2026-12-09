import structlog
from fastapi import APIRouter, HTTPException

from app.models.requests import AnalyzeRequest
from app.models.responses import AnalysisResult
from app.services import s3_service
from app.services.analysis_service import run_analysis
from app.services.bedrock_service import BedrockError

router = APIRouter(prefix="/analyze", tags=["analyze"])
logger = structlog.get_logger(__name__)

# Bedrock error code -> HTTP status. Any other code is an unexpected failure on our side (500).
_BEDROCK_STATUS = {
    "ThrottlingException": 503,
    "ServiceUnavailableException": 503,
    "ModelTimeoutException": 504,
}
_RETRY_AFTER_SECONDS = "10"


def _bedrock_http_error(error: BedrockError) -> HTTPException:
    """Turn a BedrockError into an HTTP error. The detail is the error's user-safe message."""
    status = _BEDROCK_STATUS.get(error.code, 500)
    headers = {"Retry-After": _RETRY_AFTER_SECONDS} if error.code == "ThrottlingException" else None
    return HTTPException(status_code=status, detail=str(error), headers=headers)


@router.post("", response_model=AnalysisResult)
async def analyze_resume(body: AnalyzeRequest) -> AnalysisResult:
    """
    Orchestrates the full analysis pipeline:
    1. Verify PDF exists in S3
    2. Extract text via Textract
    3. Analyze with Bedrock (Claude)
    4. Save result to DynamoDB
    5. Return structured result
    """
    if not s3_service.object_exists(body.s3_key):
        raise HTTPException(status_code=404, detail="Resume not found in storage. Please re-upload.")

    try:
        result = await run_analysis(
            s3_key=body.s3_key,
            job_description=body.job_description,
        )
    except BedrockError as e:
        if e.code not in _BEDROCK_STATUS:
            # Access denied, bad request or an unknown code: our configuration, not the user's input.
            logger.error("analysis_bedrock_unexpected", s3_key=body.s3_key, code=e.code)
        raise _bedrock_http_error(e) from e
    except RuntimeError as e:
        logger.error("analysis_failed", s3_key=body.s3_key, error=str(e))
        raise HTTPException(status_code=422, detail=str(e))

    return result
