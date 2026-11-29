from typing import Optional
from pydantic import BaseModel, Field, field_validator


class AdminUserUpdateRequest(BaseModel):
    is_active: Optional[bool] = None
    is_verified: Optional[bool] = None
    role: Optional[str] = Field(default=None, pattern="^(student|admin)$")
    display_name: Optional[str] = Field(default=None, min_length=2, max_length=120)


class AdminResetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)


class AdminFeedbackUpdateRequest(BaseModel):
    status: Optional[str] = Field(default=None, pattern="^(new|in_progress|resolved|closed)$")
    admin_notes: Optional[str] = None
    response: Optional[str] = Field(default=None, min_length=1, max_length=4000)

    @field_validator("response")
    @classmethod
    def validate_response(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not value.strip():
            raise ValueError("Response must not be empty.")
        return value.strip() if value is not None else None


class AdminReviewUpdateRequest(BaseModel):
    is_approved: Optional[bool] = None
    admin_reply: Optional[str] = None

    @field_validator("admin_reply")
    @classmethod
    def validate_admin_reply(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not value.strip():
            raise ValueError("Reply must not be empty.")
        return value.strip() if value is not None else None


class AdminReplyMessageRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)

    @field_validator("body")
    @classmethod
    def validate_body(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Reply must not be empty.")
        return value

