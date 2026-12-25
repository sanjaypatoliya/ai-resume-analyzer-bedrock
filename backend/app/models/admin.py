from pydantic import BaseModel


class UserDataDeleted(BaseModel):
    files: int
    candidates: int
    jobs: int
