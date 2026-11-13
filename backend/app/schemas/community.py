from typing import Optional
from pydantic import BaseModel, EmailStr, Field


class ReviewRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    title: str = Field(min_length=2, max_length=160)
    comment: str = Field(min_length=5, max_length=2000)
    institution_or_role: Optional[str] = Field(default=None, max_length=160)


class FeedbackRequest(BaseModel):
    sender_name: str = Field(min_length=2, max_length=120)
    sender_email: EmailStr
    category: str = Field(default="general", max_length=40)
    subject: str = Field(min_length=2, max_length=200)
    message: str = Field(min_length=5, max_length=4000)
    rating: Optional[int] = Field(default=None, ge=1, le=5)


class MessageRequest(BaseModel):
    sender_name: Optional[str] = Field(default=None, max_length=120)
    sender_email: Optional[EmailStr] = None
    subject: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=2, max_length=4000)
    thread_id: Optional[str] = None

