"""list_sessions tool handler."""

from __future__ import annotations

from typing import Any

from app.auth import CallerContext, require_student_access
from app.responses import project_session
from app.schemas import ListSessionsArgs
from app.store import Store


def list_sessions(
    store: Store, caller: CallerContext, args: ListSessionsArgs
) -> dict[str, Any]:
    """Return authorized student's sessions filtered by optional status, sorted chronologically."""
    student_id = require_student_access(store, caller, args.student_id)

    matches: list[dict[str, Any]] = []
    for session in store.sessions.values():
        if session["student_id"] != student_id:
            continue
        if args.status == "upcoming":
            if session["status"] != "scheduled" or session["start_dt"] < store.now:
                continue
        elif args.status == "past":
            if session["start_dt"] >= store.now:
                continue
        matches.append(session)

    matches.sort(key=lambda item: (item["start_dt"], item["session_id"]))
    return {"sessions": [project_session(item) for item in matches]}
