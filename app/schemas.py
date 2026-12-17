"""Strict Pydantic v2 request and tool-argument schemas."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, StrictStr

_ISO_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _require_valid_utf8(value: str) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("Value must be valid UTF-8 text.") from exc
    return value


def _require_nonblank(value: str) -> str:
    _require_valid_utf8(value)
    if not value.strip():
        raise ValueError("Value must not be blank.")
    return value


def _validate_optional_name(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("name must be a string or null.")
    _require_valid_utf8(value)
    stripped = value.strip()
    return stripped if stripped else None


def _validate_optional_iso_date(value: Any) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Date must be an ISO YYYY-MM-DD string.")
    raw = value.strip()
    if not _ISO_DATE_ONLY_RE.fullmatch(raw):
        raise ValueError("Date must be in strict YYYY-MM-DD format.")
    return date.fromisoformat(raw)


def _validate_aware_datetime(value: Any) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("new_datetime must be a non-empty ISO datetime string.")
    raw = value.strip()
    if "T" not in raw and "t" not in raw and " " not in raw:
        raise ValueError("new_datetime must include a time component.")
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("new_datetime must include a timezone offset or Z.")
    return dt


NonBlankStr = Annotated[StrictStr, AfterValidator(_require_nonblank)]
OptionalNameStr = Annotated[str | None, BeforeValidator(_validate_optional_name)]
OptionalIsoDate = Annotated[date | None, BeforeValidator(_validate_optional_iso_date)]
AwareIsoDatetime = Annotated[datetime, BeforeValidator(_validate_aware_datetime)]


class StrictModel(BaseModel):
    """Base model forbidding unknown fields and implicit coercion."""

    model_config = ConfigDict(extra="forbid", strict=True)


class ToolRequest(StrictModel):
    """Top-level envelope for POST /tools/<tool_name>."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        json_schema_extra={
            "example": {
                "caller_id": "P001",
                "role": "parent",
                "args": {},
            }
        },
    )

    caller_id: NonBlankStr
    role: Literal["teen", "parent", "coach"]
    args: dict[str, Any]


class ToolErrorDetail(BaseModel):
    """Error payload inside a failure response."""

    code: Literal["forbidden", "not_found", "invalid_request", "needs_clarification"]
    message: str


class ToolErrorResponse(BaseModel):
    """Standard failure response envelope (used for 200 domain refusals and 400/404/500 errors)."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "ok": False,
                "error": {"code": "forbidden", "message": "Access denied."},
            }
        }
    )

    ok: Literal[False]
    error: ToolErrorDetail


class ToolSuccessResponse(BaseModel):
    """Standard success response envelope."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "ok": True,
                "data": {},
            }
        }
    )

    ok: Literal[True]
    data: dict[str, Any]


class ToolCatalogItem(BaseModel):
    """Model-facing tool descriptor returned by GET /tools."""

    name: str
    description: str
    parameters: dict[str, Any]


class ListStudentsArgs(StrictModel):
    """Arguments for list_students."""

    name: OptionalNameStr = Field(
        default=None,
        description="Optional student name substring filter; blank or null returns all authorized students.",
    )


class GetRoadmapArgs(StrictModel):
    """Arguments for get_roadmap."""

    student_id: NonBlankStr = Field(description="Target student ID.")


class ListSessionsArgs(StrictModel):
    """Arguments for list_sessions."""

    student_id: NonBlankStr = Field(description="Target student ID.")
    status: Literal["upcoming", "past"] | None = Field(
        default=None,
        description="Optional filter: 'upcoming', 'past', or omitted/null for all sessions.",
    )


class GetProgressArgs(StrictModel):
    """Arguments for get_progress."""

    student_id: NonBlankStr = Field(description="Target student ID.")
    from_date: OptionalIsoDate = Field(
        default=None,
        alias="from",
        description="Optional inclusive start date in YYYY-MM-DD format.",
    )
    to: OptionalIsoDate = Field(
        default=None,
        description="Optional inclusive end date in YYYY-MM-DD format.",
    )


class SearchFaqsArgs(StrictModel):
    """Arguments for search_faqs."""

    query: NonBlankStr = Field(description="Natural-language FAQ search query.")


class RescheduleSessionArgs(StrictModel):
    """Arguments for reschedule_session."""

    session_id: NonBlankStr = Field(description="Target session ID.")
    new_datetime: AwareIsoDatetime = Field(
        description="New start datetime in ISO-8601 format with explicit timezone offset or Z."
    )


class EscalateToCoachArgs(StrictModel):
    """Arguments for escalate_to_coach."""

    student_id: NonBlankStr = Field(description="Target student ID.")
    reason: NonBlankStr = Field(description="Concise escalation reason.")
    summary: NonBlankStr = Field(description="Summary of the request or issue for the coach.")


class LogFeedbackArgs(StrictModel):
    """Arguments for log_feedback."""

    student_id: NonBlankStr = Field(description="Target student ID.")
    text: NonBlankStr = Field(description="Feedback or complaint text.")
