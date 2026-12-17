"""Centralized caller identity and target-resource authorization."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.responses import ToolDomainError
from app.store import Store


@dataclass(frozen=True)
class CallerContext:
    """Authenticated caller identity and authorized student scope."""

    caller_id: str
    role: str
    authorized_student_ids: frozenset[str]


def authenticate_caller(store: Store, raw_caller_id: str, role: str) -> CallerContext:
    """Verify caller existence under the claimed role and compute authorized students."""
    caller_id = raw_caller_id.strip()

    if role == "teen":
        if caller_id not in store.students:
            raise ToolDomainError("forbidden", "Access denied.")
        return CallerContext(
            caller_id=caller_id,
            role=role,
            authorized_student_ids=frozenset({caller_id}),
        )

    if role == "parent":
        parent = store.parents.get(caller_id)
        if parent is None:
            raise ToolDomainError("forbidden", "Access denied.")
        linked = {
            sid
            for sid in parent["student_ids"]
            if sid in store.students and caller_id in store.students[sid]["parent_ids"]
        }
        return CallerContext(
            caller_id=caller_id,
            role=role,
            authorized_student_ids=frozenset(linked),
        )

    if role == "coach":
        coach = store.coaches.get(caller_id)
        if coach is None:
            raise ToolDomainError("forbidden", "Access denied.")
        assigned = {
            sid
            for sid in coach["student_ids"]
            if sid in store.students and store.students[sid]["coach_id"] == caller_id
        }
        return CallerContext(
            caller_id=caller_id,
            role=role,
            authorized_student_ids=frozenset(assigned),
        )

    raise ToolDomainError("invalid_request", "Invalid role.")


def require_student_access(store: Store, caller: CallerContext, raw_student_id: str) -> str:
    """Verify the target student exists and is within the caller's authorized scope."""
    student_id = raw_student_id.strip()
    if student_id not in store.students:
        raise ToolDomainError("not_found", "Student not found.")
    if student_id not in caller.authorized_student_ids:
        raise ToolDomainError("forbidden", "Access denied.")
    return student_id


def require_session_access(
    store: Store, caller: CallerContext, raw_session_id: str
) -> dict[str, Any]:
    """Verify the target session exists and its student is authorized for the caller."""
    session_id = raw_session_id.strip()
    session = store.sessions.get(session_id)
    if session is None:
        raise ToolDomainError("not_found", "Session not found.")
    require_student_access(store, caller, session["student_id"])
    return session
