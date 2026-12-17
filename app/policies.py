"""Centralized scheduling and rescheduling policies verified against current FAQs (F016, F017)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

MIN_RESCHEDULE_NOTICE = timedelta(hours=12)
MAX_RESCHEDULES_PER_MONTH = 3

_IST = ZoneInfo("Asia/Kolkata")
WINTER_BREAK_START = datetime(2026, 12, 30, 0, 0, 0, tzinfo=_IST)
WINTER_BREAK_END = datetime(2027, 1, 4, 0, 0, 0, tzinfo=_IST)


def intervals_overlap(
    start_a: datetime, end_a: datetime, start_b: datetime, end_b: datetime
) -> bool:
    """Return True if half-open intervals [start_a, end_a) and [start_b, end_b) overlap."""
    return start_a < end_b and start_b < end_a


def overlaps_winter_break(new_start: datetime, new_end: datetime) -> bool:
    """Return True if [new_start, new_end) overlaps the 2026-27 winter break (Dec 30–Jan 3)."""
    return intervals_overlap(new_start, new_end, WINTER_BREAK_START, WINTER_BREAK_END)


def count_student_reschedules_in_month(
    actions: list[dict[str, Any]], student_id: str, now: datetime, tz: ZoneInfo
) -> int:
    """Count successful reschedules for student_id in the current IST action calendar month."""
    now_local = now.astimezone(tz)
    target_month = [now_local.year, now_local.month]
    return sum(
        1
        for action in actions
        if action.get("tool") == "reschedule_session"
        and action.get("student_id") == student_id
        and action.get("action_month") == target_month
    )


def find_schedule_conflict(
    sessions: dict[str, dict[str, Any]],
    *,
    exclude_session_id: str,
    student_id: str,
    mentor_id: str,
    new_start: datetime,
    new_end: datetime,
) -> bool:
    """Return True if [new_start, new_end) overlaps any other scheduled student/mentor session."""
    for session_id, other in sessions.items():
        if session_id == exclude_session_id:
            continue
        if other["status"] != "scheduled":
            continue
        if other["student_id"] != student_id and other["mentor_id"] != mentor_id:
            continue
        other_start = other["start_dt"]
        other_end = other_start + timedelta(minutes=other["duration_min"])
        if intervals_overlap(new_start, new_end, other_start, other_end):
            return True
    return False
