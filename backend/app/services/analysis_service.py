import structlog

from app.services.bedrock_service import analyze_resume
from app.services.textract_service import extract_text

logger = structlog.get_logger(__name__)


def analyze_file(s3_key: str, job_description: str) -> dict:  # type: ignore[type-arg]
    """Extract the resume text with Textract and score it with Bedrock. Saves nothing."""
    resume_text = extract_text(s3_key)
    return analyze_resume(
        resume_text=resume_text,
        job_description=job_description,
    )
