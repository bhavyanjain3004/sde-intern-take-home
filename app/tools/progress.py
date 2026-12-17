"""get_progress tool handler."""

from __future__ import annotations

from typing import Any

from app.auth import CallerContext, require_student_access
from app.responses import ToolDomainError, project_progress
from app.schemas import GetProgressArgs
from app.store import Store


def get_progress(
    store: Store, caller: CallerContext, args: GetProgressArgs
) -> dict[str, Any]:
    """Return authorized student's progress entries within an optional inclusive date range."""
    student_id = require_student_access(store, caller, args.student_id)

    from_date = args.from_date
    to_date = args.to
    if from_date is not None and to_date is not None and from_date > to_date:
        raise ToolDomainError(
            "invalid_request",
            "'from' date must not be after 'to' date.",
            status_code=400,
        )

    matches = [
        entry
        for entry in store.progress_logs
        if entry["student_id"] == student_id
        and (from_date is None or entry["date_obj"] >= from_date)
        and (to_date is None or entry["date_obj"] <= to_date)
    ]
    matches.sort(key=lambda item: (item["date_obj"], item["log_id"]))
    return {"entries": [project_progress(item) for item in matches]}
