from typing import List, Optional
from pydantic import BaseModel, Field


class NotesRequest(BaseModel):
    format_type: str = Field(default="structured", pattern="^(structured|bullet|cornell)$")
    topic_ids: List[str] = Field(default_factory=list, max_length=200)


class ExplanationRequest(BaseModel):
    reading_level: str = Field(default="intermediate", pattern="^(beginner|intermediate|advanced)$")
    include_examples: bool = True
    custom_question: Optional[str] = Field(default=None, max_length=500)
    topic_ids: List[str] = Field(default_factory=list, max_length=200)


class DiagramRequest(BaseModel):
    diagram_type: str = Field(default="flowchart", pattern="^(flowchart|mindmap|sequence)$")
    topic_ids: List[str] = Field(default_factory=list, max_length=200)


class ExamGenerateRequest(BaseModel):
    question_count: int = Field(default=5, ge=1, le=20)
    topic_id: Optional[str] = None
    topic_ids: List[str] = Field(default_factory=list, max_length=200)


class ExamAnswerItem(BaseModel):
    question_id: str
    selected_option_id: Optional[str] = None


class ExamSubmitRequest(BaseModel):
    answers: List[ExamAnswerItem]

