import re
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


def _sanitize(text: str) -> str:
    """Strip control characters and leading/trailing whitespace."""
    return re.sub(r"[\x00-\x1f\x7f]", "", text).strip()


class TikoSuggestionRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=300)
    urgency: Optional[int] = Field(None, ge=1, le=3)
    consequence: Optional[int] = Field(None, ge=1, le=3)
    impact: Optional[int] = Field(None, ge=1, le=3)
    effort: Optional[int] = Field(None, ge=1, le=3)
    dependency: Optional[int] = Field(None, ge=1, le=3)
    due_date: Optional[str] = Field(None, max_length=20)

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        v = _sanitize(v)
        if not v:
            raise ValueError("title cannot be blank")
        return v

    @field_validator("description")
    @classmethod
    def clean_description(cls, v: Optional[str]) -> Optional[str]:
        return _sanitize(v) if v is not None else None

    @field_validator("due_date")
    @classmethod
    def validate_due_date(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not re.match(r"^\d{4}-\d{2}-\d{2}$", v):
            raise ValueError("due_date must be YYYY-MM-DD")
        return v


class RewardCostRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=300)

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        v = _sanitize(v)
        if not v:
            raise ValueError("title cannot be blank")
        return v

    @field_validator("description")
    @classmethod
    def clean_description(cls, v: Optional[str]) -> Optional[str]:
        return _sanitize(v) if v is not None else None


class BreakdownRequest(BaseModel):
    task_id: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=300)
    comments: List[str] = Field(default_factory=list)
    goal_context: Optional[str] = Field(None, max_length=200)

    @field_validator("task_id")
    @classmethod
    def validate_task_id(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z0-9_\-]+$", v):
            raise ValueError("task_id must be alphanumeric with underscores/hyphens only")
        return v

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        v = _sanitize(v)
        if not v:
            raise ValueError("title cannot be blank")
        return v

    @field_validator("description")
    @classmethod
    def clean_description(cls, v: Optional[str]) -> Optional[str]:
        return _sanitize(v) if v is not None else None

    @field_validator("comments")
    @classmethod
    def validate_comments(cls, v: List[str]) -> List[str]:
        if len(v) > 5:
            raise ValueError("Maximum 5 comments allowed")
        return [_sanitize(c)[:200] for c in v if c.strip()]

    @field_validator("goal_context")
    @classmethod
    def clean_goal_context(cls, v: Optional[str]) -> Optional[str]:
        return _sanitize(v) if v is not None else None


class TaskForSchedule(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=100)
    base_tiko: int = Field(..., ge=0, le=100_000)
    urgency: int = Field(..., ge=1, le=3)
    effort: int = Field(..., ge=1, le=3)
    due_date: Optional[str] = Field(None, max_length=20)

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        return _sanitize(v)

    @field_validator("due_date")
    @classmethod
    def validate_due_date(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not re.match(r"^\d{4}-\d{2}-\d{2}$", v):
            raise ValueError("due_date must be YYYY-MM-DD")
        return v


class TimeBlock(BaseModel):
    start_minute: int = Field(..., ge=0, le=1440)
    duration_minutes: int = Field(..., ge=1, le=480)


class SchedulePreferences(BaseModel):
    work_start: int = Field(..., ge=0, le=1440)
    work_end: int = Field(..., ge=0, le=1440)

    @model_validator(mode="after")
    def check_order(self) -> "SchedulePreferences":
        if self.work_end <= self.work_start:
            raise ValueError("work_end must be after work_start")
        return self


class ScheduleSuggestRequest(BaseModel):
    tasks: List[TaskForSchedule] = Field(..., min_length=1)
    existing_blocks: List[TimeBlock] = Field(default_factory=list)
    date: str = Field(..., max_length=20)
    preferences: Optional[SchedulePreferences] = None

    @field_validator("tasks")
    @classmethod
    def validate_tasks(cls, v: List[TaskForSchedule]) -> List[TaskForSchedule]:
        if len(v) > 10:
            raise ValueError("Maximum 10 tasks allowed")
        return v

    @field_validator("existing_blocks")
    @classmethod
    def validate_blocks(cls, v: List[TimeBlock]) -> List[TimeBlock]:
        if len(v) > 30:
            raise ValueError("Maximum 30 existing blocks allowed")
        return v

    @field_validator("date")
    @classmethod
    def validate_date(cls, v: str) -> str:
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", v):
            raise ValueError("date must be YYYY-MM-DD")
        return v


class InsightsRequest(BaseModel):
    period: str = Field(..., min_length=1, max_length=50)
    tikos_earned: int = Field(..., ge=0)
    tikos_lost: int = Field(..., ge=0)
    tasks_completed: int = Field(..., ge=0)
    tasks_missed: int = Field(..., ge=0)
    top_categories: List[str] = Field(default_factory=list)
    completion_rate: float = Field(..., ge=0.0, le=1.0)

    @field_validator("period")
    @classmethod
    def clean_period(cls, v: str) -> str:
        return _sanitize(v)

    @field_validator("top_categories")
    @classmethod
    def validate_categories(cls, v: List[str]) -> List[str]:
        if len(v) > 10:
            raise ValueError("Maximum 10 categories allowed")
        return [_sanitize(c)[:50] for c in v if c.strip()]


class TaskDescriptionRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)
    context: Optional[str] = Field(None, max_length=300)

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        v = _sanitize(v)
        if not v:
            raise ValueError("title cannot be blank")
        return v

    @field_validator("context")
    @classmethod
    def clean_context(cls, v: Optional[str]) -> Optional[str]:
        return _sanitize(v) if v is not None else None
