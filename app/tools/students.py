"""list_students tool handler."""

from __future__ import annotations

from typing import Any

from app.auth import CallerContext
from app.normalization import normalize_name_key
from app.responses import project_student
from app.schemas import ListStudentsArgs
from app.store import Store


def list_students(
    store: Store, caller: CallerContext, args: ListStudentsArgs
) -> dict[str, Any]:
    """Return authorized students sorted by ID, optionally filtered by normalized name."""
    needle = normalize_name_key(args.name) if args.name is not None else None
    students: list[dict[str, Any]] = []

    for student_id in sorted(caller.authorized_student_ids):
        student = store.students[student_id]
        if needle is not None and needle not in normalize_name_key(student["name"]):
            continue
        students.append(project_student(student))

    return {"students": students}
