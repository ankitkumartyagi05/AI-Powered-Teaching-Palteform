from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, EmailStr, Field


class ConsentSubmitRequest(BaseModel):
    consent_type: str = Field(min_length=3, max_length=64)
    policy_version: str = Field(default="2026.1", max_length=24)
    is_given: bool = True


class ConsentWithdrawRequest(BaseModel):
    consent_type: str = Field(min_length=3, max_length=64)


class ConsentRecordResponse(BaseModel):
    id: str
    consent_type: str
    policy_version: str
    is_given: bool
    withdrawn_at: Optional[datetime] = None
    created_at: datetime


class GrievanceSubmitRequest(BaseModel):
    complainant_name: str = Field(min_length=2, max_length=120)
    complainant_email: EmailStr
    category: str = Field(pattern="^(data_access|data_correction|data_erasure|minor_data|consent_withdrawal|security_concern|other)$")
    subject: str = Field(min_length=4, max_length=200)
    description: str = Field(min_length=10, max_length=5000)


class GrievanceResponse(BaseModel):
    ticket_number: str
    status: str
    category: str
    subject: str
    created_at: datetime
    message: str


class DataExportResponse(BaseModel):
    export_timestamp: datetime
    platform: str
    user_id: str
    profile: Dict[str, Any]
    consents: List[Dict[str, Any]]
    learning_videos: List[Dict[str, Any]]
    topic_progress: List[Dict[str, Any]] = Field(default_factory=list)
    topic_scratchpads: List[Dict[str, Any]] = Field(default_factory=list)
    exam_attempts: List[Dict[str, Any]]
    reviews: List[Dict[str, Any]]
    feedback_submissions: List[Dict[str, Any]]
    privacy_notice: str

