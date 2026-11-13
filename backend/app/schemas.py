from pydantic import BaseModel, Field, field_validator


class ConfirmSystemRequest(BaseModel):
    system_name: str = Field(min_length=2, max_length=120)
    edition: str = Field(min_length=1, max_length=80)

    @field_validator("system_name", "edition", mode="before")
    @classmethod
    def strip_system_values(cls, value):
        return value.strip() if isinstance(value, str) else value


class SearchRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)

    @field_validator("question", mode="before")
    @classmethod
    def strip_question(cls, value):
        return value.strip() if isinstance(value, str) else value


class InviteAcceptRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)

    @field_validator("token", mode="before")
    @classmethod
    def strip_token(cls, value):
        return value.strip() if isinstance(value, str) else value


class FeedbackRequest(BaseModel):
    helpful: bool

