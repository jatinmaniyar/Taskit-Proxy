from typing import List, Optional

from pydantic import BaseModel


class TikoSuggestionResponse(BaseModel):
    urgency: int
    consequence: int
    impact: int
    effort: int
    dependency: int
    reasoning: str


class RewardCostResponse(BaseModel):
    tiko_cost: int
    category: str
    reasoning: str


class SubtaskItem(BaseModel):
    title: str
    description: str
    urgency: int
    consequence: int
    impact: int
    effort: int
    dependency: int


class BreakdownResponse(BaseModel):
    subtasks: List[SubtaskItem]


class ScheduleSuggestionItem(BaseModel):
    task_id: str
    start_minute: int
    duration_minutes: int
    reason: str


class ScheduleSuggestResponse(BaseModel):
    suggestions: List[ScheduleSuggestionItem]


class InsightsResponse(BaseModel):
    digest_text: str
    action_items: List[str]
    highlight: str


class TaskDescriptionResponse(BaseModel):
    description: str
    tags: List[str]


class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None
