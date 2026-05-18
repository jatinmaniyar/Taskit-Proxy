import json
import logging
import re
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from app.middleware.rate_limit import limiter
from app.models.requests import (
    BreakdownRequest,
    InsightsRequest,
    RewardCostRequest,
    ScheduleSuggestRequest,
    TaskDescriptionRequest,
    TikoSuggestionRequest,
)
from app.models.responses import (
    BreakdownResponse,
    InsightsResponse,
    RewardCostResponse,
    ScheduleSuggestResponse,
    ScheduleSuggestionItem,
    SubtaskItem,
    TaskDescriptionResponse,
    TikoSuggestionResponse,
)
from app.services.gemini import GeminiError, call_gemini

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai", tags=["ai"])

_RATE_LIMIT = "30/hour;100/day"
_VALID_DIMS = {1, 2, 3}
_VALID_CATEGORIES = {"small_treat", "medium_reward", "big_reward", "major_reward"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _require_dim(data: Dict[str, Any], name: str) -> int:
    val = data.get(name)
    if not isinstance(val, int) or val not in _VALID_DIMS:
        raise ValueError(f"'{name}' must be 1, 2, or 3 — got {val!r}")
    return val


def _require_all_dims(data: Dict[str, Any]) -> Dict[str, int]:
    return {d: _require_dim(data, d) for d in ("urgency", "consequence", "impact", "effort", "dependency")}


def _gemini_503() -> HTTPException:
    return HTTPException(status_code=503, detail={"error": "ai_unavailable"})


# ---------------------------------------------------------------------------
# POST /ai/tiko-suggestion
# ---------------------------------------------------------------------------


@router.post("/tiko-suggestion", response_model=TikoSuggestionResponse)
@limiter.limit(_RATE_LIMIT)
async def tiko_suggestion(request: Request, body: TikoSuggestionRequest):
    parts = [f"Task: {body.title}"]
    if body.description:
        parts.append(f"Description: {body.description}")
    if body.due_date:
        parts.append(f"Due date: {body.due_date}")

    existing_lines = []
    for dim in ("urgency", "consequence", "impact", "effort", "dependency"):
        val = getattr(body, dim)
        if val is not None:
            existing_lines.append(f"  {dim}: {val} (user-provided, keep unless clearly wrong)")
    if existing_lines:
        parts.append("Existing values:\n" + "\n".join(existing_lines))

    task_block = "\n".join(parts)

    prompt = f"""Analyze this task and suggest a value of 1 (low), 2 (medium), or 3 (high) for each dimension.

{task_block}

Dimension guide:
- urgency: time sensitivity (1=flexible, 2=needed soon, 3=immediately critical)
- consequence: cost of skipping (1=minor, 2=significant, 3=severe)
- impact: significance of outcome (1=small, 2=moderate, 3=major)
- effort: work required (1=<30 min, 2=1-4 hrs, 3=>4 hrs)
- dependency: blocks others (1=independent, 2=some depend on it, 3=critical blocker)

Return ONLY valid JSON, no markdown:
{{"urgency":int,"consequence":int,"impact":int,"effort":int,"dependency":int,"reasoning":"<=120 chars explaining choices"}}"""

    try:
        data = await call_gemini(prompt)
    except GeminiError as e:
        logger.warning("Gemini error in tiko-suggestion: %s", e)
        raise _gemini_503()

    try:
        dims = _require_all_dims(data)
        reasoning = str(data.get("reasoning", ""))[:120]
        return TikoSuggestionResponse(**dims, reasoning=reasoning)
    except (ValueError, TypeError, KeyError) as e:
        logger.error("Validation error in tiko-suggestion: %s | data=%s", e, data)
        raise _gemini_503()


# ---------------------------------------------------------------------------
# POST /ai/reward-cost
# ---------------------------------------------------------------------------


@router.post("/reward-cost", response_model=RewardCostResponse)
@limiter.limit(_RATE_LIMIT)
async def reward_cost(request: Request, body: RewardCostRequest):
    desc_line = f"\nDescription: {body.description}" if body.description else ""

    prompt = f"""Estimate the significance of this reward and assign a Tiko cost (integer, 15–2000).

Reward: {body.title}{desc_line}

Cost scale:
- small_treat  : 15–99   (coffee, snack, 15-min break)
- medium_reward: 100–499 (movie night, nice meal, item under $20)
- big_reward   : 500–999 (experience, gadget, day trip, item $20–$100)
- major_reward : 1000–2000 (vacation, major purchase >$100, life milestone)

Return ONLY valid JSON, no markdown:
{{"tiko_cost":int,"category":"small_treat|medium_reward|big_reward|major_reward","reasoning":"<=120 chars"}}"""

    try:
        data = await call_gemini(prompt)
    except GeminiError as e:
        logger.warning("Gemini error in reward-cost: %s", e)
        raise _gemini_503()

    try:
        tiko_cost = int(data["tiko_cost"])
        if not (15 <= tiko_cost <= 2000):
            raise ValueError(f"tiko_cost {tiko_cost} out of range 15–2000")

        category = str(data.get("category", ""))
        if category not in _VALID_CATEGORIES:
            raise ValueError(f"Invalid category: {category!r}")

        reasoning = str(data.get("reasoning", ""))[:120]
        return RewardCostResponse(tiko_cost=tiko_cost, category=category, reasoning=reasoning)
    except (ValueError, TypeError, KeyError) as e:
        logger.error("Validation error in reward-cost: %s | data=%s", e, data)
        raise _gemini_503()


# ---------------------------------------------------------------------------
# POST /ai/breakdown
# ---------------------------------------------------------------------------


@router.post("/breakdown", response_model=BreakdownResponse)
@limiter.limit(_RATE_LIMIT)
async def breakdown(request: Request, body: BreakdownRequest):
    parts = [f"Goal: {body.title}"]
    if body.description:
        parts.append(f"Description: {body.description}")
    if body.goal_context:
        parts.append(f"Context: {body.goal_context}")
    if body.comments:
        parts.append("Comments:\n" + "\n".join(f"- {c}" for c in body.comments))

    goal_block = "\n".join(parts)

    prompt = f"""Break this goal into 2–8 concrete, actionable subtasks. Each subtask must be completable in one focused session.

{goal_block}

For each subtask provide dimensions (1=low, 2=medium, 3=high):
- urgency: time-sensitivity within the project
- consequence: impact of skipping this subtask
- impact: contribution to the overall goal
- effort: time required (1=<30 min, 2=1-4 hrs, 3=>4 hrs)
- dependency: whether later subtasks depend on this one being done first

Return ONLY valid JSON, no markdown:
{{"subtasks":[{{"title":"str","description":"1-2 sentence description","urgency":int,"consequence":int,"impact":int,"effort":int,"dependency":int}}]}}"""

    try:
        data = await call_gemini(prompt)
    except GeminiError as e:
        logger.warning("Gemini error in breakdown: %s", e)
        raise _gemini_503()

    try:
        raw = data.get("subtasks", [])
        if not isinstance(raw, list):
            raise ValueError("'subtasks' must be a list")
        if not (2 <= len(raw) <= 8):
            raise ValueError(f"Expected 2–8 subtasks, got {len(raw)}")

        subtasks = []
        for i, s in enumerate(raw):
            dims = _require_all_dims(s)
            subtasks.append(
                SubtaskItem(
                    title=str(s.get("title", ""))[:100],
                    description=str(s.get("description", ""))[:300],
                    **dims,
                )
            )

        return BreakdownResponse(subtasks=subtasks)
    except (ValueError, TypeError, KeyError) as e:
        logger.error("Validation error in breakdown: %s | data=%s", e, data)
        raise _gemini_503()


# ---------------------------------------------------------------------------
# POST /ai/schedule-suggest
# ---------------------------------------------------------------------------


@router.post("/schedule-suggest", response_model=ScheduleSuggestResponse)
@limiter.limit(_RATE_LIMIT)
async def schedule_suggest(request: Request, body: ScheduleSuggestRequest):
    prefs_line = ""
    if body.preferences:
        ws = body.preferences.work_start
        we = body.preferences.work_end
        prefs_line = f"\nPreferred work window: {ws // 60:02d}:{ws % 60:02d}–{we // 60:02d}:{we % 60:02d}"

    tasks_payload = [
        {
            "id": t.id,
            "title": t.title,
            "base_tiko": t.base_tiko,
            "urgency": t.urgency,
            "effort": t.effort,
            **({"due_date": t.due_date} if t.due_date else {}),
        }
        for t in body.tasks
    ]

    blocks_payload = [
        {"start_minute": b.start_minute, "duration_minutes": b.duration_minutes}
        for b in body.existing_blocks
    ]

    prompt = f"""Suggest optimal time slots for these tasks.

Date: {body.date}{prefs_line}
Schedulable window: minutes 360 (06:00) to 1380 (23:00).

Tasks:
{json.dumps(tasks_payload, indent=2)}

Already-blocked slots (minutes from midnight):
{json.dumps(blocks_payload, indent=2)}

Rules (strictly enforced):
1. start_minute must be a multiple of 30.
2. start_minute must be between 360 and 1380 inclusive.
3. Suggested slot must NOT overlap any blocked slot or another suggestion.
4. duration_minutes: effort=1 → 30-60, effort=2 → 60-120, effort=3 → 120-180.
5. Schedule urgent (urgency=3) and high base_tiko tasks earlier in the day.
6. Omit tasks that cannot fit without violating the rules.

Return ONLY valid JSON, no markdown:
{{"suggestions":[{{"task_id":"str","start_minute":int,"duration_minutes":int,"reason":"brief reason"}}]}}"""

    try:
        data = await call_gemini(prompt)
    except GeminiError as e:
        logger.warning("Gemini error in schedule-suggest: %s", e)
        raise _gemini_503()

    try:
        raw = data.get("suggestions", [])
        if not isinstance(raw, list):
            raise ValueError("'suggestions' must be a list")

        valid_ids = {t.id for t in body.tasks}
        existing_intervals = [
            (b.start_minute, b.start_minute + b.duration_minutes)
            for b in body.existing_blocks
        ]

        suggestions: list[ScheduleSuggestionItem] = []
        scheduled_intervals: list[tuple[int, int]] = []

        for s in raw:
            task_id = str(s.get("task_id", ""))
            if task_id not in valid_ids:
                raise ValueError(f"Unknown task_id: {task_id!r}")

            start = int(s["start_minute"])
            duration = int(s["duration_minutes"])

            if start % 30 != 0:
                raise ValueError(f"start_minute {start} is not a multiple of 30")
            if not (360 <= start <= 1380):
                raise ValueError(f"start_minute {start} outside allowed range 360–1380")
            if duration <= 0:
                raise ValueError(f"duration_minutes must be positive, got {duration}")

            end = start + duration

            for ex_s, ex_e in existing_intervals:
                if start < ex_e and end > ex_s:
                    raise ValueError(
                        f"Slot [{start},{end}) for task {task_id!r} overlaps existing block [{ex_s},{ex_e})"
                    )

            for sc_s, sc_e in scheduled_intervals:
                if start < sc_e and end > sc_s:
                    raise ValueError(
                        f"Slot [{start},{end}) for task {task_id!r} overlaps another suggestion [{sc_s},{sc_e})"
                    )

            scheduled_intervals.append((start, end))
            suggestions.append(
                ScheduleSuggestionItem(
                    task_id=task_id,
                    start_minute=start,
                    duration_minutes=duration,
                    reason=str(s.get("reason", ""))[:200],
                )
            )

        return ScheduleSuggestResponse(suggestions=suggestions)
    except (ValueError, TypeError, KeyError) as e:
        logger.error("Validation error in schedule-suggest: %s | data=%s", e, data)
        raise _gemini_503()


# ---------------------------------------------------------------------------
# POST /ai/insights
# ---------------------------------------------------------------------------


@router.post("/insights", response_model=InsightsResponse)
@limiter.limit(_RATE_LIMIT)
async def insights(request: Request, body: InsightsRequest):
    completion_pct = round(body.completion_rate * 100, 1)
    cats = ", ".join(body.top_categories) if body.top_categories else "none tracked"

    prompt = f"""Write a friendly, motivating productivity summary. Be warm and specific — not corporate.

Period: {body.period}
Tikos earned: {body.tikos_earned} | Tikos lost: {body.tikos_lost}
Tasks completed: {body.tasks_completed} | Tasks missed: {body.tasks_missed} ({completion_pct}% completion rate)
Top categories: {cats}

Return ONLY valid JSON, no markdown:
{{
  "digest_text": "friendly summary mentioning specific numbers — max 280 chars",
  "action_items": ["actionable tip 1 (max 80 chars)", "tip 2", "tip 3"],
  "highlight": "single punchy headline for the period — max 60 chars"
}}

Rules: digest_text ≤280 chars, max 3 action_items each ≤80 chars, highlight ≤60 chars."""

    try:
        data = await call_gemini(prompt)
    except GeminiError as e:
        logger.warning("Gemini error in insights: %s", e)
        raise _gemini_503()

    try:
        digest_text = str(data.get("digest_text", ""))[:280]
        if not digest_text:
            raise ValueError("Missing 'digest_text'")

        raw_items = data.get("action_items", [])
        if not isinstance(raw_items, list):
            raise ValueError("'action_items' must be a list")
        action_items = [str(item)[:80] for item in raw_items[:3]]

        highlight = str(data.get("highlight", ""))[:60]
        if not highlight:
            raise ValueError("Missing 'highlight'")

        return InsightsResponse(digest_text=digest_text, action_items=action_items, highlight=highlight)
    except (ValueError, TypeError, KeyError) as e:
        logger.error("Validation error in insights: %s | data=%s", e, data)
        raise _gemini_503()


# ---------------------------------------------------------------------------
# POST /ai/task-description
# ---------------------------------------------------------------------------


@router.post("/task-description", response_model=TaskDescriptionResponse)
@limiter.limit(_RATE_LIMIT)
async def task_description(request: Request, body: TaskDescriptionRequest):
    context_line = f"\nContext: {body.context}" if body.context else ""

    prompt = f"""Write a clear, actionable task description and suggest relevant tags.

Task title: {body.title}{context_line}

Return ONLY valid JSON, no markdown:
{{"description":"start with a verb, be specific and actionable — max 200 chars","tags":["tag1","tag2"]}}

Tag rules: max 4 tags, each max 20 chars, lowercase, use-hyphens-not-spaces, no special chars."""

    try:
        data = await call_gemini(prompt)
    except GeminiError as e:
        logger.warning("Gemini error in task-description: %s", e)
        raise _gemini_503()

    try:
        description = str(data.get("description", ""))[:200]
        if not description:
            raise ValueError("Missing 'description'")

        raw_tags = data.get("tags", [])
        if not isinstance(raw_tags, list):
            raise ValueError("'tags' must be a list")

        tags = []
        for t in raw_tags[:4]:
            cleaned = re.sub(r"[^a-z0-9\-]", "", str(t).lower().strip())[:20]
            if cleaned:
                tags.append(cleaned)

        return TaskDescriptionResponse(description=description, tags=tags)
    except (ValueError, TypeError, KeyError) as e:
        logger.error("Validation error in task-description: %s | data=%s", e, data)
        raise _gemini_503()
