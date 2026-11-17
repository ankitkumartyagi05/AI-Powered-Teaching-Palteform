from typing import Optional
from pydantic import BaseModel, Field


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


class AdminReviewUpdateRequest(BaseModel):
    is_approved: Optional[bool] = None
    admin_reply: Optional[str] = None


class AdminReplyMessageRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)

