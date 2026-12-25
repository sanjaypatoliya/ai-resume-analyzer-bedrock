from pydantic import BaseModel, Field, field_validator, model_validator

TITLE_MAX = 200
DESCRIPTION_MAX = 10_000


def _clean(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Must not be empty")
    return value


class JobCreate(BaseModel):
    title: str = Field(max_length=TITLE_MAX)
    description: str = Field(max_length=DESCRIPTION_MAX)

    _clean_title = field_validator("title")(_clean)
    _clean_description = field_validator("description")(_clean)


class JobUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=TITLE_MAX)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX)

    @field_validator("title", "description")
    @classmethod
    def _clean_if_set(cls, v: str | None) -> str | None:
        return None if v is None else _clean(v)

    @model_validator(mode="after")
    def _needs_a_change(self) -> "JobUpdate":
        if self.title is None and self.description is None:
            raise ValueError("Give a title or a description to change")
        return self


class Job(BaseModel):
    job_id: str
    owner_id: str
    title: str
    description: str
    created_at: str
    updated_at: str
