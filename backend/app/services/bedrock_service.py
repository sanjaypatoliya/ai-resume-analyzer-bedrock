import json
import re
from typing import Any

import structlog
from botocore.config import Config
from botocore.exceptions import (
    ClientError,
    ConnectTimeoutError,
    EndpointConnectionError,
    ReadTimeoutError,
)
from pydantic import ValidationError

from app.config import get_settings
from app.models.responses import AnalysisPayload
from app.services.s3_service import _get_client

logger = structlog.get_logger(__name__)

TOOL_NAME = "submit_analysis"

# One try plus one retry when the model's answer is unusable
MAX_ATTEMPTS = 2


class _InvalidResponse(Exception):
    """The model answered, but the answer could not be parsed or failed validation."""


class BedrockError(RuntimeError):
    """Bedrock could not be reached or refused the call.

    `code` is the AWS error code (or a botocore failure mapped to one) so callers can pick
    a status. The message is safe to show a user: it never contains AWS error text or any
    resume content. A RuntimeError subclass, so existing `except RuntimeError` still works.
    """

    def __init__(self, code: str, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


_MSG_BUSY = "AI service is busy — try again shortly"
_MSG_TIMEOUT = "AI analysis timed out — try again in 30 seconds"
_MSG_UNAVAILABLE = "AI service is unavailable — try again shortly"
_MSG_FAILED = "AI analysis failed"

# AWS error code -> (user-facing message, retryable). Any other code gets _MSG_FAILED.
_AWS_ERRORS = {
    "ThrottlingException": (_MSG_BUSY, True),
    "ModelTimeoutException": (_MSG_TIMEOUT, True),
}


def _to_bedrock_error(exc: Exception) -> BedrockError:
    """Log a failed Converse call (server side only) and map it to a BedrockError."""
    if isinstance(exc, ClientError):
        error = exc.response.get("Error", {})
        meta = exc.response.get("ResponseMetadata", {})
        code = error.get("Code") or "UnknownError"
        logger.error(
            "bedrock_failed",
            code=code,
            status=meta.get("HTTPStatusCode"),
            request_id=meta.get("RequestId"),
            message=error.get("Message"),
        )
        message, retryable = _AWS_ERRORS.get(code, (_MSG_FAILED, False))
        return BedrockError(code, message, retryable)

    if isinstance(exc, ReadTimeoutError):
        logger.error("bedrock_failed", code="ModelTimeoutException", reason="read_timeout")
        return BedrockError("ModelTimeoutException", _MSG_TIMEOUT, retryable=True)

    logger.error(
        "bedrock_failed", code="ServiceUnavailableException", reason=type(exc).__name__
    )
    return BedrockError("ServiceUnavailableException", _MSG_UNAVAILABLE, retryable=True)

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
  ],
  "candidate_name": "<the candidate's full name, or null if the resume does not state it>",
  "candidate_email": "<the candidate's email address, or null if the resume does not state it>"
}}
Never guess the name or email: use null when the resume does not contain them."""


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


def _inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Return the schema with every `$ref` replaced by its definition and `$defs` removed.

    Pydantic emits nested models as `$defs` plus `$ref`. Inlining them keeps the tool
    schema self-contained, so it does not depend on the service resolving references.
    """
    defs = schema.get("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return resolve(defs[node["$ref"].rsplit("/", 1)[-1]])
            return {key: resolve(value) for key, value in node.items() if key != "$defs"}
        if isinstance(node, list):
            return [resolve(item) for item in node]
        return node

    resolved: dict[str, Any] = resolve(schema)
    return resolved


def _tool_config() -> dict[str, Any]:
    """Converse toolConfig that forces the model to answer through `submit_analysis`."""
    return {
        "tools": [
            {
                "toolSpec": {
                    "name": TOOL_NAME,
                    "description": "Submit the structured resume analysis.",
                    "inputSchema": {"json": _inline_refs(AnalysisPayload.model_json_schema())},
                }
            }
        ],
        "toolChoice": {"tool": {"name": TOOL_NAME}},
    }


def _tool_input(response: dict[str, Any]) -> dict[str, Any] | None:
    """Return the `submit_analysis` arguments from a Converse response, or None if absent."""
    try:
        blocks = response["output"]["message"]["content"]
    except (KeyError, TypeError):
        return None
    for block in blocks:
        tool_use = block.get("toolUse") if isinstance(block, dict) else None
        if (
            tool_use
            and tool_use.get("name") == TOOL_NAME
            and isinstance(tool_use.get("input"), dict)
        ):
            tool_input: dict[str, Any] = tool_use["input"]
            return tool_input
    return None


def _parse_text(response: dict[str, Any]) -> dict[str, Any]:
    """Prompt-and-parse path: pull JSON out of the first text block."""
    try:
        content = response["output"]["message"]["content"][0]["text"]
    except (KeyError, IndexError, TypeError) as e:
        logger.warning("bedrock_unexpected_response")
        raise _InvalidResponse from e

    # Strip markdown fences if model adds them
    content = re.sub(r"```json|```", "", content).strip()

    # Find JSON object in response
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if match:
        content = match.group(0)

    logger.info("bedrock_response_received", content_length=len(content))

    try:
        result: dict[str, Any] = json.loads(content)
    except json.JSONDecodeError as e:
        # Log the length only: the model output can echo resume details
        logger.warning("bedrock_parse_failed", content_length=len(content))
        raise _InvalidResponse from e
    return result


def _validated_result(response: dict[str, Any], use_tool: bool) -> dict[str, Any]:
    """Extract the analysis from a Converse response and validate it.

    Raises _InvalidResponse if it cannot be parsed or does not match AnalysisPayload.
    """
    result: Any = _tool_input(response) if use_tool else None
    if result is None:
        if use_tool:
            logger.warning("bedrock_tool_use_missing")
        result = _parse_text(response)

    try:
        payload = AnalysisPayload.model_validate(result)
    except ValidationError as e:
        # Log field locations and error types only: error inputs can echo resume details
        problems = [f"{'.'.join(str(p) for p in err['loc'])}: {err['type']}" for err in e.errors()]
        logger.warning("bedrock_validation_failed", problems=problems)
        raise _InvalidResponse from e
    return payload.model_dump()


def analyze_resume(resume_text: str, job_description: str) -> dict:  # type: ignore[type-arg]
    """Call Bedrock (Converse API) to analyze resume against job description."""
    settings = get_settings()

    client = _bedrock_client()

    user_message = ANALYSIS_PROMPT.format(
        resume_text=resume_text[:6000],
        job_description=job_description[:2000],
    )

    request: dict[str, Any] = {
        "modelId": settings.bedrock_model_id,
        "system": [{"text": SYSTEM_PROMPT}],
        "messages": [{"role": "user", "content": [{"text": user_message}]}],
        "inferenceConfig": {
            "maxTokens": settings.bedrock_max_tokens,
            "temperature": settings.bedrock_temperature,
        },
    }
    if settings.bedrock_use_tool:
        request["toolConfig"] = _tool_config()

    logger.info("bedrock_invoke", model=settings.bedrock_model_id, use_tool=settings.bedrock_use_tool)

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = client.converse(**request)
        except (ClientError, ReadTimeoutError, ConnectTimeoutError, EndpointConnectionError) as e:
            # Not retried here: botocore already retries transient failures
            raise _to_bedrock_error(e) from e

        try:
            result = _validated_result(response, settings.bedrock_use_tool)
        except _InvalidResponse:
            logger.warning("bedrock_invalid_response", attempt=attempt, max_attempts=MAX_ATTEMPTS)
            continue

        logger.info("bedrock_complete", overall_score=result.get("overall_score"), attempt=attempt)
        return result

    logger.error("bedrock_gave_up", attempts=MAX_ATTEMPTS)
    raise RuntimeError("Failed to parse AI response — try again")
