"""Standardized response envelopes and domain error types."""

from __future__ import annotations

from typing import Any, Literal

from fastapi.responses import JSONResponse

ErrorCode = Literal["forbidden", "not_found", "invalid_request", "needs_clarification"]


class ToolDomainError(Exception):
    """Expected domain or validation error mapped to the standard error envelope."""

    def __init__(self, code: ErrorCode, message: str, status_code: int = 200) -> None:
        super().__init__(message)
        self.code: ErrorCode = code
        self.message = message
        self.status_code = status_code


def success_response(data: dict[str, Any], status_code: int = 200) -> JSONResponse:
    """Build the standard success envelope."""
    return JSONResponse(status_code=status_code, content={"ok": True, "data": data})


def error_response(
    code: ErrorCode, message: str, status_code: int = 200
) -> JSONResponse:
    """Build the standard failure envelope without echoing raw input."""
    return JSONResponse(
        status_code=status_code,
        content={"ok": False, "error": {"code": code, "message": message}},
    )


def project_student(student: dict[str, Any]) -> dict[str, Any]:
    """Return only allowlisted public student fields."""
    return {
        "student_id": student["student_id"],
        "name": student["name"],
        "grade": student["grade"],
        "coach_id": student["coach_id"],
        "status": student["status"],
    }


def project_roadmap(roadmap: dict[str, Any]) -> dict[str, Any]:
    """Return only allowlisted nested roadmap fields."""
    return {
        "student_id": roadmap["student_id"],
        "updated_at": roadmap["updated_at"],
        "goals": [
            {
                "goal_id": goal["goal_id"],
                "title": goal["title"],
                "milestones": [
                    {
                        "milestone_id": ms["milestone_id"],
                        "title": ms["title"],
                        "status": ms["status"],
                        "due_date": ms["due_date"],
                    }
                    for ms in goal["milestones"]
                ],
            }
            for goal in roadmap["goals"]
        ],
    }


def project_session(session: dict[str, Any]) -> dict[str, Any]:
    """Return only allowlisted public session fields (never internal_note or mentor_id)."""
    return {
        "session_id": session["session_id"],
        "student_id": session["student_id"],
        "type": session["type"],
        "mentor_name": session["mentor_name"],
        "start": session["start"],
        "duration_min": session["duration_min"],
        "status": session["status"],
        "summary": session["summary_for_family"],
    }


def project_progress(entry: dict[str, Any]) -> dict[str, Any]:
    """Return only allowlisted public progress fields (never logged_by)."""
    return {
        "log_id": entry["log_id"],
        "student_id": entry["student_id"],
        "date": entry["date"],
        "text": entry["text"],
    }


def project_faq(faq: dict[str, Any]) -> dict[str, Any]:
    """Return only allowlisted public FAQ fields (never category or audience)."""
    return {
        "faq_id": faq["faq_id"],
        "question": faq["question"],
        "answer": faq["answer"],
        "updated_at": faq["updated_at"],
    }
