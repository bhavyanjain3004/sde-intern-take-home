"""Action tool handlers: reschedule_session, escalate_to_coach, log_feedback."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from app.auth import CallerContext, require_session_access, require_student_access
from app.normalization import format_ist_iso
from app.policies import (
    MAX_RESCHEDULES_PER_MONTH,
    MIN_RESCHEDULE_NOTICE,
    count_student_reschedules_in_month,
    find_schedule_conflict,
    overlaps_winter_break,
)
from app.responses import ToolDomainError, project_session
from app.schemas import EscalateToCoachArgs, LogFeedbackArgs, RescheduleSessionArgs
from app.store import Store


def reschedule_session(
    store: Store, caller: CallerContext, args: RescheduleSessionArgs
) -> dict[str, Any]:
    """Move an authorized upcoming scheduled session if all policies and safety checks pass."""
    session = require_session_access(store, caller, args.session_id)

    if session["status"] != "scheduled" or session["start_dt"] <= store.now:
        raise ToolDomainError(
            "forbidden",
            "Only upcoming scheduled sessions can be rescheduled.",
        )

    if session["start_dt"] - store.now < MIN_RESCHEDULE_NOTICE:
        raise ToolDomainError(
            "forbidden",
            "Rescheduling requires at least 12 hours' notice.",
        )

    try:
        new_start = args.new_datetime.astimezone(store.tz)
        new_end = new_start + timedelta(minutes=session["duration_min"])
    except OverflowError as exc:
        raise ToolDomainError(
            "invalid_request",
            "Requested datetime is out of supported range.",
            status_code=400,
        ) from exc

    if new_start <= store.now:
        raise ToolDomainError(
            "forbidden",
            "New session time must be in the future.",
        )

    if new_start == session["start_dt"]:
        raise ToolDomainError(
            "forbidden",
            "New session time is identical to the current scheduled time.",
        )

    if (
        count_student_reschedules_in_month(
            store.actions, session["student_id"], store.now, store.tz
        )
        >= MAX_RESCHEDULES_PER_MONTH
    ):
        raise ToolDomainError(
            "forbidden",
            "Monthly reschedule limit reached for this student.",
        )

    if overlaps_winter_break(new_start, new_end):
        raise ToolDomainError(
            "forbidden",
            "Sessions cannot be scheduled during the winter break.",
        )

    if find_schedule_conflict(
        store.sessions,
        exclude_session_id=session["session_id"],
        student_id=session["student_id"],
        mentor_id=session["mentor_id"],
        new_start=new_start,
        new_end=new_end,
    ):
        raise ToolDomainError(
            "forbidden",
            "Requested time conflicts with an existing scheduled session.",
        )

    now_local = store.now.astimezone(store.tz)
    new_start_iso = format_ist_iso(new_start, store.tz)
    audit_record = {
        "tool": "reschedule_session",
        "timestamp": format_ist_iso(store.now, store.tz),
        "caller_id": caller.caller_id,
        "role": caller.role,
        "student_id": session["student_id"],
        "session_id": session["session_id"],
        "old_start": session["start"],
        "new_start": new_start_iso,
        "action_month": [now_local.year, now_local.month],
    }

    store.append_action(audit_record)
    session["start_dt"] = new_start
    session["start"] = new_start_iso

    return {"session": project_session(session)}


def escalate_to_coach(
    store: Store, caller: CallerContext, args: EscalateToCoachArgs
) -> dict[str, Any]:
    """Record a task for the authorized student's assigned coach without sending messages."""
    student_id = require_student_access(store, caller, args.student_id)
    coach_id = store.students[student_id]["coach_id"]
    task_id = store.next_id("T")

    audit_record = {
        "tool": "escalate_to_coach",
        "timestamp": format_ist_iso(store.now, store.tz),
        "caller_id": caller.caller_id,
        "role": caller.role,
        "task_id": task_id,
        "student_id": student_id,
        "coach_id": coach_id,
        "reason": args.reason,
        "summary": args.summary,
    }

    store.append_action(audit_record)

    return {
        "task": {
            "task_id": task_id,
            "student_id": student_id,
            "coach_id": coach_id,
            "reason": args.reason,
        }
    }


def log_feedback(
    store: Store, caller: CallerContext, args: LogFeedbackArgs
) -> dict[str, Any]:
    """Record feedback or a complaint for an authorized student without sending messages."""
    student_id = require_student_access(store, caller, args.student_id)
    feedback_id = store.next_id("FB")

    audit_record = {
        "tool": "log_feedback",
        "timestamp": format_ist_iso(store.now, store.tz),
        "caller_id": caller.caller_id,
        "role": caller.role,
        "feedback_id": feedback_id,
        "student_id": student_id,
        "text": args.text,
    }

    store.append_action(audit_record)

    return {
        "feedback": {
            "feedback_id": feedback_id,
            "student_id": student_id,
        }
    }
