import json
import re

import structlog
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import get_settings
from app.services.s3_service import _get_client

logger = structlog.get_logger(__name__)

SYSTEM_PROMPT = """You are an expert resume analyst and career coach.
Analyze the provided resume against the job description and respond with valid JSON only.
No markdown, no explanation, no code fences — just the raw JSON object."""

ANALYSIS_PROMPT = """Analyze this resume against the job description below.

RESUME:
{resume_text}

JOB DESCRIPTION:
{job_description}

Return a JSON object with exactly this structure:
{{
  "overall_score": <integer 0-100>,
  "categories": [
    {{"name": "Skills Match", "score": <integer 0-100>, "rationale": "<one sentence>"}},
    {{"name": "Experience Level", "score": <integer 0-100>, "rationale": "<one sentence>"}},
    {{"name": "Education", "score": <integer 0-100>, "rationale": "<one sentence>"}},
    {{"name": "Keywords", "score": <integer 0-100>, "rationale": "<one sentence>"}},
    {{"name": "ATS Formatting", "score": <integer 0-100>, "rationale": "<one sentence>"}}
  ],
  "skills": ["<skill1>", "<skill2>"],
  "experience": [
    {{"title": "<job title>", "company": "<company>", "duration": "<e.g. 2021-2024>"}}
  ],
  "education": [
    {{"degree": "<degree name>", "institution": "<university>", "year": "<graduation year>"}}
  ],
  "suggestions": [
    "<specific actionable improvement 1>",
    "<specific actionable improvement 2>",
    "<specific actionable improvement 3>"
  ]
}}"""


def _bedrock_client():  # type: ignore[no-untyped-def]
    """Build the bedrock-runtime client in the Bedrock region with timeout and retry settings."""
    settings = get_settings()
    return _get_client(
        "bedrock-runtime",
        region=settings.bedrock_region,
        config=Config(
            read_timeout=settings.bedrock_read_timeout,
            retries={"max_attempts": settings.bedrock_max_attempts, "mode": "standard"},
        ),
    )


def analyze_resume(resume_text: str, job_description: str) -> dict:  # type: ignore[type-arg]
    """Call Bedrock (Converse API) to analyze resume against job description."""
    settings = get_settings()

    client = _bedrock_client()

    user_message = ANALYSIS_PROMPT.format(
        resume_text=resume_text[:6000],
        job_description=job_description[:2000],
    )

    logger.info("bedrock_invoke", model=settings.bedrock_model_id)

    try:
        response = client.converse(
            modelId=settings.bedrock_model_id,
            system=[{"text": SYSTEM_PROMPT}],
            messages=[{"role": "user", "content": [{"text": user_message}]}],
            inferenceConfig={
                "maxTokens": settings.bedrock_max_tokens,
                "temperature": settings.bedrock_temperature,
            },
        )
    except ClientError as e:
        error = e.response.get("Error", {})
        logger.error("bedrock_failed", code=error.get("Code"), message=error.get("Message"))
        raise RuntimeError("AI analysis failed") from e

    try:
        content = response["output"]["message"]["content"][0]["text"]
    except (KeyError, IndexError, TypeError) as e:
        logger.error("bedrock_unexpected_response")
        raise RuntimeError("Failed to parse AI response — try again") from e

    # Strip markdown fences if model adds them
    content = re.sub(r"```json|```", "", content).strip()

    # Find JSON object in response
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if match:
        content = match.group(0)

    logger.info("bedrock_response_received", content_length=len(content))

    try:
        result: dict = json.loads(content)  # type: ignore[type-arg]
    except json.JSONDecodeError as e:
        # Log the length only: the model output can echo resume details
        logger.error("bedrock_parse_failed", content_length=len(content))
        raise RuntimeError("Failed to parse AI response — try again") from e

    logger.info("bedrock_complete", overall_score=result.get("overall_score"))
    return result
