import structlog
from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import ADMIN, RECRUITER, require_role
from app.config import get_settings
from app.models.candidates import JobUploadItem, JobUploadRequest, JobUploadResponse
from app.services import jobs_service, s3_service
from app.services.auth_service import CurrentUser

router = APIRouter(prefix="/jobs", tags=["candidates"])
logger = structlog.get_logger(__name__)

_staff = require_role(ADMIN, RECRUITER)


@router.post("/{job_id}/upload", response_model=JobUploadResponse)
def get_job_upload_urls(
    job_id: str, body: JobUploadRequest, user: CurrentUser = Depends(_staff)
) -> JobUploadResponse:
    """Presigned upload URLs for resumes of one job.

    Keys are `uploads/{owner_id}/{job_id}/{uuid}/{file}`. The owner is the job's owner, so an
    admin's uploads use the same prefix as the recruiter's.
    """
    job = jobs_service.get_job(user, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    prefix = f"uploads/{job['owner_id']}/{job['job_id']}"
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
