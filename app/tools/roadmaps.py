"""get_roadmap tool handler."""

from __future__ import annotations

import re
from typing import Any

from app.auth import CallerContext, require_student_access
from app.normalization import normalize_name_key, parse_date_flexible
from app.responses import ToolDomainError, project_roadmap
from app.schemas import GetRoadmapArgs
from app.store import Store

_INCOMPLETE_STATUS_PATTERN = (
    r"(?:still\s+pending|not\s+submitted(?:\s+yet)?|not\s+started|not\s+done|not\s+completed|incomplete)"
)


def _has_direct_incomplete_status(log_text_key: str, ms_title_key: str) -> bool:
    """Return True if an explicit incomplete status is directly attached to ms_title_key."""
    pattern = re.compile(
        rf"(?:['\"]?){re.escape(ms_title_key)}(?:['\"]?)"
        rf"\s*(?:[:,—-]?\s*(?:is|are|remains)\s+|[:,—-]?\s*)"
        rf"{_INCOMPLETE_STATUS_PATTERN}\b(?=\s*(?:[.;,!?:]|$))"
    )
    return pattern.search(log_text_key) is not None


def _find_milestone_contradiction(
    store: Store, student_id: str, roadmap: dict[str, Any]
) -> str | None:
    """Check whether a newer same-student progress log explicitly contradicts a done milestone."""
    roadmap_updated = parse_date_flexible(roadmap["updated_at"])
    newer_logs = sorted(
        (
            entry
            for entry in store.progress_logs
            if entry["student_id"] == student_id and entry["date_obj"] > roadmap_updated
        ),
        key=lambda item: (item["date_obj"], item["log_id"]),
    )
    if not newer_logs:
        return None

    for goal in roadmap["goals"]:
        for ms in goal["milestones"]:
            if ms["status"] != "done":
                continue
            ms_title_key = normalize_name_key(ms["title"])
            if not ms_title_key:
                continue
            for entry in newer_logs:
                log_text_key = normalize_name_key(entry["text"])
                if _has_direct_incomplete_status(log_text_key, ms_title_key):
                    return (
                        f"Milestone '{ms['title']}' is marked done as of {roadmap['updated_at']}, "
                        f"but progress entry {entry['log_id']} on {entry['date']} states it is "
                        "still pending or not submitted."
                    )
    return None


def get_roadmap(
    store: Store, caller: CallerContext, args: GetRoadmapArgs
) -> dict[str, Any]:
    """Return an authorized student's roadmap unless contradicted by newer progress logs."""
    student_id = require_student_access(store, caller, args.student_id)
    roadmap = store.roadmaps.get(student_id)
    if roadmap is None:
        raise ToolDomainError("not_found", "Roadmap not found.")

    contradiction = _find_milestone_contradiction(store, student_id, roadmap)
    if contradiction is not None:
        raise ToolDomainError("needs_clarification", contradiction)

    return project_roadmap(roadmap)
