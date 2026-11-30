from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class YoutubeVideoRequest(BaseModel):
    url: str = Field(min_length=10, max_length=2048)


class YoutubePlaylistRequest(BaseModel):
    url: str = Field(min_length=10, max_length=2048)
    max_videos: Optional[int] = Field(default=10, ge=1, le=50)
    course_prefix: Optional[str] = Field(default=None, max_length=80)


class UploadInitiateRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(default="video/mp4", max_length=100)
    size_bytes: int = Field(gt=0)
    temporary_storage_consent: bool


class UploadCompleteRequest(BaseModel):
    object_key: str


class PositionUpdateRequest(BaseModel):
    position_seconds: int = Field(ge=0)


class SegmentLockRequest(BaseModel):
    hour: int = Field(ge=1, le=24)


class ScratchpadUpdateRequest(BaseModel):
    content: str = ""


class TopicProgressUpdateRequest(BaseModel):
    watched_seconds: int = Field(ge=0, default=0)
    completion_percent: float = Field(ge=0, le=100, default=0)
    completed_manually: bool = False
    last_position_seconds: int = Field(ge=0, default=0)


class TopicSelectionUpdateRequest(BaseModel):
    topic_ids: List[str] = Field(default_factory=list, max_length=200)


class VideoOut(BaseModel):
    id: str
    source_type: str
    source_url: Optional[str] = None
    title: str
    duration_seconds: Optional[int] = None
    processing_status: str
    last_position_seconds: int = 0
    locked_hour: Optional[int] = None
    created_at: datetime


class JobOut(BaseModel):
    id: str
    video_id: str
    job_type: str
    status: str
    stage: str
    progress_percent: int = 0
    error_code: Optional[str] = None

