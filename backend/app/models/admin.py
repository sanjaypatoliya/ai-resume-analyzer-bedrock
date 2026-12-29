from uuid import UUID

from pydantic import BaseModel


class UserDataDeleted(BaseModel):
    files: int
    candidates: int
    jobs: int


class ReassignJobs(BaseModel):
    new_owner_id: UUID


class JobsReassigned(BaseModel):
    jobs: int
