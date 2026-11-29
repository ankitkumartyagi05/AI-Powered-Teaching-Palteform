from typing import Optional
from pydantic import BaseModel, EmailStr, Field, field_validator


class ReviewRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    title: str = Field(min_length=2, max_length=160)
    comment: str = Field(min_length=5, max_length=2000)
    institution_or_role: Optional[str] = Field(default=None, max_length=160)

    @field_validator("title", "comment")
    @classmethod
    def trim_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Text must not be empty.")
        return value

    @field_validator("institution_or_role")
    @classmethod
    def trim_optional_text(cls, value: Optional[str]) -> Optional[str]:
        return value.strip() if value and value.strip() else None


class FeedbackRequest(BaseModel):
    sender_name: str = Field(min_length=2, max_length=120)
    sender_email: EmailStr
    category: str = Field(default="general", max_length=40)
    subject: str = Field(min_length=2, max_length=200)
    message: str = Field(min_length=5, max_length=4000)
    rating: Optional[int] = Field(default=None, ge=1, le=5)

    @field_validator("sender_name", "subject", "message")
    @classmethod
    def trim_feedback_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Text must not be empty.")
        return value


class MessageRequest(BaseModel):
    sender_name: Optional[str] = Field(default=None, max_length=120)
    sender_email: Optional[EmailStr] = None
    subject: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=2, max_length=4000)
    thread_id: Optional[str] = None

    @field_validator("sender_name", "subject", "body")
    @classmethod
    def trim_message_text(cls, value: Optional[str] = None) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Text must not be empty.")
        return value

