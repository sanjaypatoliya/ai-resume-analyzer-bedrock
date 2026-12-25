import structlog
from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.auth import ADMIN, RECRUITER, require_role
from app.models.jobs import Job, JobCreate, JobUpdate
from app.services import jobs_service, user_data_service
from app.services.auth_service import CurrentUser

router = APIRouter(prefix="/jobs", tags=["jobs"])
logger = structlog.get_logger(__name__)

# The owner always comes from the verified token, never from the request body.
_staff = require_role(ADMIN, RECRUITER)


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")


@router.post("", response_model=Job, status_code=status.HTTP_201_CREATED)
def create_job(body: JobCreate, user: CurrentUser = Depends(_staff)) -> dict:
    return jobs_service.create_job(user, body)


@router.get("", response_model=list[Job])
def list_jobs(user: CurrentUser = Depends(_staff)) -> list[dict]:
    return jobs_service.list_jobs(user)


@router.get("/{job_id}", response_model=Job)
def get_job(job_id: str, user: CurrentUser = Depends(_staff)) -> dict:
    job = jobs_service.get_job(user, job_id)
    if job is None:
        raise _not_found()
    return job


@router.patch("/{job_id}", response_model=Job)
def update_job(job_id: str, body: JobUpdate, user: CurrentUser = Depends(_staff)) -> dict:
    job = jobs_service.update_job(user, job_id, body)
    if job is None:
        raise _not_found()
    return job


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: str, user: CurrentUser = Depends(_staff)) -> Response:
    """Delete a job with its candidates and resume files. The job row goes last, so a failure part
    way leaves the job in place and the delete can be tried again."""
    job = jobs_service.get_job(user, job_id)
    if job is None:
        raise _not_found()
    user_data_service.delete_job_contents(job)
    if not jobs_service.delete_job(user, job_id):
        raise _not_found()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
