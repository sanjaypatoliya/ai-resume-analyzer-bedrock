from uuid import UUID

import structlog
from fastapi import APIRouter, Depends

from app.auth import ADMIN, require_role
from app.models.admin import UserDataDeleted
from app.services import user_data_service
from app.services.auth_service import CurrentUser

router = APIRouter(prefix="/admin", tags=["admin"])
logger = structlog.get_logger(__name__)


@router.delete("/users/{user_id}/data", response_model=UserDataDeleted)
def delete_user_data(user_id: UUID, admin: CurrentUser = Depends(require_role(ADMIN))) -> dict[str, int]:
    """Delete a user's uploaded files, candidates and jobs. The Cognito user stays.

    `user_id` is the user's Cognito `sub`, which is a UUID. Safe to call again.
    """
    result = user_data_service.delete_user_data(str(user_id))
    logger.info("admin_deleted_user_data", admin=admin.sub, user_id=str(user_id), **result)
    return result
