import structlog
from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import ADMIN, RECRUITER, require_role
from app.config import get_settings
from app.models.candidates import (
    Candidate,
    CandidateCreate,
    JobUploadItem,
    JobUploadRequest,
    JobUploadResponse,
    ResumeUrlResponse,
)
from app.services import candidates_service, jobs_service, s3_service
from app.services.auth_service import CurrentUser
from app.services.bedrock_service import BedrockError

router = APIRouter(prefix="/jobs", tags=["candidates"])
logger = structlog.get_logger(__name__)

_staff = require_role(ADMIN, RECRUITER)

# Bedrock error code -> HTTP status. Any other code is an unexpected failure on our side (500).
_BEDROCK_STATUS = {
    "ThrottlingException": 503,
    "ServiceUnavailableException": 503,
    "ModelTimeoutException": 504,
}
_RETRY_AFTER_SECONDS = "10"


def _bedrock_http_error(error: BedrockError) -> HTTPException:
    """Turn a BedrockError into an HTTP error. The detail is the error's user-safe message."""
    code = _BEDROCK_STATUS.get(error.code, 500)
    headers = {"Retry-After": _RETRY_AFTER_SECONDS} if error.code == "ThrottlingException" else None
    return HTTPException(status_code=code, detail=str(error), headers=headers)


def _job_or_404(user: CurrentUser, job_id: str) -> dict:
    job = jobs_service.get_job(user, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


@router.post("/{job_id}/upload", response_model=JobUploadResponse)
def get_job_upload_urls(
    job_id: str, body: JobUploadRequest, user: CurrentUser = Depends(_staff)
) -> JobUploadResponse:
    """Presigned upload URLs for resumes of one job.

    Keys are `uploads/{job_id}/{uuid}/{file}`. The owner is not in the key, so a job can change
    owner without any file moving.
    """
    job = _job_or_404(user, job_id)

    prefix = f"uploads/{job['job_id']}"
    expires_in = get_settings().s3_presigned_url_expiry
    uploads = []
    for file_name in body.file_names:
        signed = s3_service.generate_presigned_upload_url(file_name, prefix=prefix)
        uploads.append(
            JobUploadItem(
                file_name=file_name,
                upload_url=signed["upload_url"],
                upload_fields=signed["upload_fields"],  # type: ignore[arg-type]
                s3_key=signed["s3_key"],
                expires_in=expires_in,
            )
        )

    logger.info("job_upload_urls_issued", job_id=job_id, count=len(uploads))
    return JobUploadResponse(uploads=uploads)


@router.post("/{job_id}/candidates", response_model=Candidate)
def add_candidate(job_id: str, body: CandidateCreate, user: CurrentUser = Depends(_staff)) -> dict:
    """Analyse one uploaded resume against the job and store the candidate.

    The file must be one this job's upload URLs produced. Sending the same key again returns
    the stored candidate. Nothing is written to the old results table.
    """
    job = _job_or_404(user, job_id)

    prefix = f"uploads/{job['job_id']}/"
    if not body.s3_key.startswith(prefix) or ".." in body.s3_key.split("/"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="File does not belong to this job")

    existing = candidates_service.get_candidate(job_id, candidates_service.candidate_id_for(body.s3_key))
    if existing is not None:
        return existing

    if not s3_service.object_exists(body.s3_key):
        raise HTTPException(status_code=404, detail="Resume not found in storage. Please re-upload.")

    try:
        return candidates_service.analyze_candidate(job, body.s3_key)
    except BedrockError as e:
        if e.code not in _BEDROCK_STATUS:
            logger.error("candidate_bedrock_unexpected", job_id=job_id, code=e.code)
        raise _bedrock_http_error(e) from e
    except RuntimeError as e:
        logger.error("candidate_analysis_failed", job_id=job_id, error=str(e))
        raise HTTPException(status_code=422, detail=str(e))


@router.get("/{job_id}/candidates", response_model=list[Candidate])
def list_candidates(job_id: str, user: CurrentUser = Depends(_staff)) -> list[dict]:
    """The job's candidates, ranked by score (highest first, ties newest first)."""
    _job_or_404(user, job_id)
    return candidates_service.list_candidates(job_id)


@router.get("/{job_id}/candidates/{candidate_id}/resume", response_model=ResumeUrlResponse)
def get_candidate_resume(job_id: str, candidate_id: str, user: CurrentUser = Depends(_staff)) -> dict:
    """A short-lived link that opens the candidate's resume PDF."""
    job = _job_or_404(user, job_id)
    url = candidates_service.resume_url(job, candidate_id)
    if url is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume not found")
    return {"url": url}


@router.delete("/{job_id}/candidates/{candidate_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_candidate(job_id: str, candidate_id: str, user: CurrentUser = Depends(_staff)) -> None:
    """Permanently delete one candidate and their resume file."""
    job = _job_or_404(user, job_id)
    if not candidates_service.delete_candidate(job, candidate_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Candidate not found")
