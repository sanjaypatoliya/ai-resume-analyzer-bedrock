from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import ADMIN, require_role
from app.models.admin import JobsReassigned, ReassignJobs, UserDataDeleted
from app.services import user_data_service
from app.services.auth_service import CurrentUser

router = APIRouter(prefix="/admin", tags=["admin"])
logger = structlog.get_logger(__name__)


@router.post("/users/{user_id}/reassign-jobs", response_model=JobsReassigned)
def reassign_jobs(
    user_id: UUID, body: ReassignJobs, admin: CurrentUser = Depends(require_role(ADMIN))
) -> dict[str, int]:
    """Give all of a user's jobs to another user. Candidates and files go with them.

    Both ids are Cognito `sub` values. The new owner is not looked up, so check the id.
    Safe to call again: it returns 0 once the jobs have moved.
    """
    if body.new_owner_id == user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="New owner is the same user")
    moved = user_data_service.reassign_jobs(str(user_id), str(body.new_owner_id))
    logger.info("admin_reassigned_jobs", admin=admin.sub, user_id=str(user_id), new_owner=str(body.new_owner_id), jobs=moved)
    return {"jobs": moved}


@router.delete("/users/{user_id}/data", response_model=UserDataDeleted)
def delete_user_data(
    user_id: UUID,
    delete_jobs: bool = False,
    dry_run: bool = False,
    admin: CurrentUser = Depends(require_role(ADMIN)),
) -> dict[str, int]:
    """Delete a user's uploaded files, candidates and jobs. The Cognito user stays.

    `user_id` is the user's Cognito `sub`, which is a UUID. A user who still owns jobs is refused
    with 409 until the jobs are reassigned, or `delete_jobs=true` says to delete them too.
    `dry_run=true` only reports what would be removed. Safe to call again.
    """
    if dry_run:
        return user_data_service.count_user_data(str(user_id))

    if not delete_jobs:
        jobs = user_data_service.count_jobs(str(user_id))
        if jobs:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"User still owns {jobs} job(s). Reassign them, or pass delete_jobs=true to delete them.",
            )

    result = user_data_service.delete_user_data(str(user_id))
    logger.info("admin_deleted_user_data", admin=admin.sub, user_id=str(user_id), **result)
    return result
