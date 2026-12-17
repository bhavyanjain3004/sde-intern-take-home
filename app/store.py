"""In-memory data store, normalization loader, and reset management."""

from __future__ import annotations

import copy
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.normalization import (
    DataLoadError,
    build_canonical_id_map,
    clean_display_name,
    dedup_by_id,
    format_ist_iso,
    normalize_summary,
    parse_date_flexible,
    parse_iso_datetime,
    resolve_canonical_id,
)

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_LOG_PATH = Path(__file__).resolve().parent.parent / "actions_log.jsonl"


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DataLoadError(f"Failed to load {path.name}: {exc}") from exc


class Store:
    """Thread-safe in-memory store backed by normalized JSON snapshots."""

    def __init__(
        self,
        data_dir: Path | None = None,
        log_path: Path | None = None,
    ) -> None:
        self.data_dir = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
        self.log_path = Path(log_path) if log_path is not None else DEFAULT_LOG_PATH
        self.lock = threading.Lock()

        self.tz: ZoneInfo
        self.now: datetime
        self.students: dict[str, dict[str, Any]] = {}
        self.parents: dict[str, dict[str, Any]] = {}
        self.coaches: dict[str, dict[str, Any]] = {}
        self.roadmaps: dict[str, dict[str, Any]] = {}
        self.sessions: dict[str, dict[str, Any]] = {}
        self.progress_logs: list[dict[str, Any]] = []
        self.faqs: list[dict[str, Any]] = []
        self.actions: list[dict[str, Any]] = []
        self._id_counters: dict[str, int] = {}

        snapshot = self._load_snapshot()
        self._apply_snapshot(snapshot)

    def _load_snapshot(self) -> dict[str, Any]:
        meta = _read_json(self.data_dir / "meta.json")
        if not isinstance(meta, dict):
            raise DataLoadError("meta.json must be a JSON object.")
        tz_name = meta.get("timezone")
        if not isinstance(tz_name, str) or not tz_name.strip():
            raise DataLoadError("meta.json missing valid timezone.")
        try:
            tz = ZoneInfo(tz_name.strip())
        except ZoneInfoNotFoundError as exc:
            raise DataLoadError(f"Unknown timezone in meta.json: {tz_name!r}.") from exc
        now = parse_iso_datetime(meta.get("now", ""), tz)

        raw_students = _read_json(self.data_dir / "students.json")
        raw_parents = _read_json(self.data_dir / "parents.json")
        raw_coaches = _read_json(self.data_dir / "coaches.json")
        raw_roadmaps = _read_json(self.data_dir / "roadmaps.json")
        raw_sessions = _read_json(self.data_dir / "sessions.json")
        raw_progress = _read_json(self.data_dir / "progress_logs.json")
        raw_faqs = _read_json(self.data_dir / "faqs.json")

        for label, payload in [
            ("students.json", raw_students),
            ("parents.json", raw_parents),
            ("coaches.json", raw_coaches),
            ("roadmaps.json", raw_roadmaps),
            ("sessions.json", raw_sessions),
            ("progress_logs.json", raw_progress),
            ("faqs.json", raw_faqs),
        ]:
            if not isinstance(payload, list):
                raise DataLoadError(f"{label} must be a JSON array.")

        students = dedup_by_id(raw_students, "student_id", "student")
        parents = dedup_by_id(raw_parents, "parent_id", "parent")
        coaches = dedup_by_id(raw_coaches, "coach_id", "coach")
        roadmaps = dedup_by_id(raw_roadmaps, "student_id", "roadmap")
        sessions = dedup_by_id(raw_sessions, "session_id", "session")
        progress_by_id = dedup_by_id(raw_progress, "log_id", "progress_log")
        faqs_by_id = dedup_by_id(raw_faqs, "faq_id", "faq")

        student_id_map = build_canonical_id_map(students.keys(), "student")
        parent_id_map = build_canonical_id_map(parents.keys(), "parent")
        coach_id_map = build_canonical_id_map(coaches.keys(), "coach")

        self._normalize_people(students, parents, coaches, student_id_map, parent_id_map, coach_id_map)
        self._normalize_roadmaps(roadmaps, student_id_map)
        self._normalize_sessions(sessions, student_id_map, tz)
        progress_logs = self._normalize_progress(list(progress_by_id.values()), student_id_map)
        faqs = self._normalize_faqs(list(faqs_by_id.values()))

        return {
            "tz": tz,
            "now": now,
            "students": students,
            "parents": parents,
            "coaches": coaches,
            "roadmaps": roadmaps,
            "sessions": sessions,
            "progress_logs": progress_logs,
            "faqs": faqs,
        }

    def _normalize_people(
        self,
        students: dict[str, dict[str, Any]],
        parents: dict[str, dict[str, Any]],
        coaches: dict[str, dict[str, Any]],
        student_id_map: dict[str, str],
        parent_id_map: dict[str, str],
        coach_id_map: dict[str, str],
    ) -> None:
        for sid, student in students.items():
            student["name"] = clean_display_name(student.get("name", ""))
            student["joined_on"] = parse_date_flexible(student.get("joined_on", "")).isoformat()
            student["coach_id"] = resolve_canonical_id(
                student.get("coach_id", ""), coach_id_map, "coach"
            )
            raw_pids = student.get("parent_ids")
            if not isinstance(raw_pids, list):
                raise DataLoadError(f"Student {sid} parent_ids must be a list.")
            student["parent_ids"] = [
                resolve_canonical_id(pid, parent_id_map, "parent") for pid in raw_pids
            ]

        for pid, parent in parents.items():
            parent["name"] = clean_display_name(parent.get("name", ""))
            raw_sids = parent.get("student_ids")
            if not isinstance(raw_sids, list):
                raise DataLoadError(f"Parent {pid} student_ids must be a list.")
            parent["student_ids"] = [
                resolve_canonical_id(sid, student_id_map, "student") for sid in raw_sids
            ]

        for cid, coach in coaches.items():
            coach["name"] = clean_display_name(coach.get("name", ""))
            raw_sids = coach.get("student_ids")
            if not isinstance(raw_sids, list):
                raise DataLoadError(f"Coach {cid} student_ids must be a list.")
            coach["student_ids"] = [
                resolve_canonical_id(sid, student_id_map, "student") for sid in raw_sids
            ]

        # Validate reciprocal relationships on load.
        for sid, student in students.items():
            cid = student["coach_id"]
            if sid not in coaches[cid]["student_ids"]:
                raise DataLoadError(f"Asymmetric coach link between {sid} and {cid}.")
            for pid in student["parent_ids"]:
                if sid not in parents[pid]["student_ids"]:
                    raise DataLoadError(f"Asymmetric parent link between {sid} and {pid}.")

        for pid, parent in parents.items():
            for sid in parent["student_ids"]:
                if pid not in students[sid]["parent_ids"]:
                    raise DataLoadError(f"Asymmetric parent link between {pid} and {sid}.")

        for cid, coach in coaches.items():
            for sid in coach["student_ids"]:
                if students[sid]["coach_id"] != cid:
                    raise DataLoadError(f"Asymmetric coach link between {cid} and {sid}.")

    def _normalize_roadmaps(
        self, roadmaps: dict[str, dict[str, Any]], student_id_map: dict[str, str]
    ) -> None:
        normalized: dict[str, dict[str, Any]] = {}
        for raw_sid, roadmap in roadmaps.items():
            sid = resolve_canonical_id(raw_sid, student_id_map, "student")
            updated_at = parse_date_flexible(roadmap.get("updated_at", "")).isoformat()
            goals = roadmap.get("goals")
            if not isinstance(goals, list):
                raise DataLoadError(f"Roadmap {sid} goals must be a list.")
            clean_goals: list[dict[str, Any]] = []
            for goal in goals:
                if not isinstance(goal, dict):
                    raise DataLoadError(f"Malformed goal in roadmap {sid}.")
                milestones = goal.get("milestones")
                if not isinstance(milestones, list):
                    raise DataLoadError(f"Malformed milestones in roadmap {sid}.")
                clean_milestones = []
                for ms in milestones:
                    if not isinstance(ms, dict):
                        raise DataLoadError(f"Malformed milestone in roadmap {sid}.")
                    ms_copy = copy.deepcopy(ms)
                    ms_copy["due_date"] = parse_date_flexible(
                        ms_copy.get("due_date", "")
                    ).isoformat()
                    clean_milestones.append(ms_copy)
                clean_goals.append(
                    {
                        "goal_id": goal["goal_id"],
                        "title": goal["title"],
                        "milestones": clean_milestones,
                    }
                )
            normalized[sid] = {
                "student_id": sid,
                "updated_at": updated_at,
                "goals": clean_goals,
            }
        roadmaps.clear()
        roadmaps.update(normalized)

    def _normalize_sessions(
        self,
        sessions: dict[str, dict[str, Any]],
        student_id_map: dict[str, str],
        tz: ZoneInfo,
    ) -> None:
        for sess_id, session in sessions.items():
            session["student_id"] = resolve_canonical_id(
                session.get("student_id", ""), student_id_map, "student"
            )
            start_dt = parse_iso_datetime(session.get("start", ""), tz)
            duration = session.get("duration_min")
            if not isinstance(duration, int) or isinstance(duration, bool) or duration <= 0:
                raise DataLoadError(f"Session {sess_id} has invalid duration_min: {duration!r}.")
            session["start_dt"] = start_dt
            session["start"] = format_ist_iso(start_dt, tz)
            session["summary_for_family"] = normalize_summary(session.get("summary_for_family"))

    def _normalize_progress(
        self, records: list[dict[str, Any]], student_id_map: dict[str, str]
    ) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        for entry in records:
            item = dict(entry)
            item["student_id"] = resolve_canonical_id(
                item.get("student_id", ""), student_id_map, "student"
            )
            parsed_date = parse_date_flexible(item.get("date", ""))
            item["date_obj"] = parsed_date
            item["date"] = parsed_date.isoformat()
            normalized.append(item)
        return normalized

    def _normalize_faqs(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        for faq in records:
            item = dict(faq)
            parsed_date = parse_date_flexible(item.get("updated_at", ""))
            item["updated_at_date"] = parsed_date
            item["updated_at"] = parsed_date.isoformat()
            normalized.append(item)
        return normalized

    def _apply_snapshot(self, snapshot: dict[str, Any]) -> None:
        self.tz = snapshot["tz"]
        self.now = snapshot["now"]
        self.students = snapshot["students"]
        self.parents = snapshot["parents"]
        self.coaches = snapshot["coaches"]
        self.roadmaps = snapshot["roadmaps"]
        self.sessions = snapshot["sessions"]
        self.progress_logs = snapshot["progress_logs"]
        self.faqs = snapshot["faqs"]
        self.actions = []
        self._id_counters = {}

    def next_id(self, prefix: str) -> str:
        """Generate a unique sequential ID for prefix while store.lock is held."""
        seq = self._id_counters.get(prefix, 0) + 1
        self._id_counters[prefix] = seq
        return f"{prefix}-{seq:04d}"

    def append_action(self, record: dict[str, Any]) -> None:
        """Serialize and append one JSONL audit line; roll back partial write on failure."""
        line = json.dumps(record, ensure_ascii=False) + "\n"
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        prior_size = self.log_path.stat().st_size if self.log_path.exists() else 0
        try:
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(line)
                handle.flush()
        except OSError:
            try:
                if self.log_path.exists():
                    with self.log_path.open("r+b") as handle:
                        handle.truncate(prior_size)
            except OSError:
                pass
            raise
        self.actions.append(record)

    def reset(self) -> None:
        """Restore the normalized original dataset and clear the action log."""
        with self.lock:
            snapshot = self._load_snapshot()
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self.log_path.write_text("", encoding="utf-8")
            self._apply_snapshot(snapshot)
