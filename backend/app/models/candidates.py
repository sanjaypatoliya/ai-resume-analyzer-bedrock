import re

from pydantic import BaseModel, Field, field_validator

from app.models.responses import (
    CategoryScore,
    EducationItem,
    ExperienceItem,
    UploadResponse,
)

MAX_FILES_PER_UPLOAD = 10
MAX_FILE_NAME_LENGTH = 200


def base_name(name: str) -> str:
    """The last path segment of a file name, for either kind of path separator."""
    return re.split(r"[\\/]", name.strip())[-1].strip()


class JobUploadRequest(BaseModel):
    file_names: list[str] = Field(min_length=1, max_length=MAX_FILES_PER_UPLOAD)

    @field_validator("file_names")
    @classmethod
    def only_pdf_base_names(cls, names: list[str]) -> list[str]:
        cleaned = []
        for name in names:
            name = base_name(name)
            if not name or len(name) > MAX_FILE_NAME_LENGTH:
                raise ValueError(f"File names must be 1 to {MAX_FILE_NAME_LENGTH} characters")
            if not name.lower().endswith(".pdf"):
                raise ValueError("Only PDF files are supported")
            cleaned.append(name)
        return cleaned


class JobUploadItem(UploadResponse):
    file_name: str


class JobUploadResponse(BaseModel):
    uploads: list[JobUploadItem]


class ResumeUrlResponse(BaseModel):
    url: str


class CandidateCreate(BaseModel):
    s3_key: str = Field(min_length=1, max_length=1024)


class Candidate(BaseModel):
    job_id: str
    candidate_id: str
    file_name: str
    s3_key: str
    status: str
    created_at: str
    candidate_name: str | None = None
    candidate_email: str | None = None
    overall_score: int
    categories: list[CategoryScore]
    skills: list[str]
    experience: list[ExperienceItem]
    education: list[EducationItem]
