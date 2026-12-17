"""Tests for dataset loading, normalization, and fixed clock."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.normalization import DataLoadError, normalize_name_key
from app.store import DEFAULT_DATA_DIR, Store

ORIGINAL_HASHES = {
    "ASSIGNMENT.md": "395ef8b72748d760483b3318b121ba593abc7897ec57d43a93150ff1eaa41a12",
    "coaches.json": "914db14e6f5c9a0007fe8d8d3a9bcbf0968822794564df96d195bcbb4259af22",
    "faqs.json": "83b3142eaa3df6d6f42d6ccdd5c4c4823aa33fc27ba498520d376083558f2616",
    "meta.json": "144c3951ad009efb0ad19ab9bbc9db056652b80977910807afce2fea0d07c28d",
    "parents.json": "7c06576f38d1ff8145c4f805b6faa562d57ddd65d6c9338986bd16ab8b9dbb5d",
    "progress_logs.json": "ca03607e5df902e27bafa9edfc2a4fcb69b3a40200d02eb8c93cb4726300c7ef",
    "roadmaps.json": "f4c5cebd09d409a08201d22f9f0f534a8e09c0cd999018f6c812f73f02bb4a9e",
    "sample_calls.json": "bce4e2e685c04b62df3113d7c694b41aeaf457208071c011ab7007e0de3b85c3",
    "sessions.json": "0f08b53356694dae1c60b66e7d0fe7d6b4a48c070fbc1b3a23450f7c018607ee",
    "students.json": "4c7de3d196011ef06f2cf54ccabfb4e9300e03fb0367bebe4294538930b35dcb",
}


def test_n01_deduplicates_identical_s057(store: Store) -> None:
    """69 raw sessions collapse to 68 unique sessions; S057 appears once."""
    raw_sessions = json.loads((DEFAULT_DATA_DIR / "sessions.json").read_text(encoding="utf-8"))
    s057_raw = [item for item in raw_sessions if item["session_id"] == "S057"]
    assert len(raw_sessions) == 69
    assert len(s057_raw) == 2
    assert s057_raw[0] == s057_raw[1]

    assert len(store.sessions) == 68
    assert "S057" in store.sessions


def test_n02_normalizes_slash_dates(store: Store) -> None:
    """DD/MM/YYYY progress dates (L006, L023, L042) normalize to ISO YYYY-MM-DD."""
    by_id = {entry["log_id"]: entry for entry in store.progress_logs}
    assert by_id["L006"]["date"] == "2026-12-17"
    assert by_id["L023"]["date"] == "2026-12-07"
    assert by_id["L042"]["date"] == "2026-11-09"


def test_n03_canonicalizes_l010_lowercase_student_id(store: Store) -> None:
    """L010 lowercase 'st003' resolves to canonical 'ST003'; all 57 logs kept."""
    assert len(store.progress_logs) == 57
    by_id = {entry["log_id"]: entry for entry in store.progress_logs}
    assert by_id["L010"]["student_id"] == "ST003"


def test_n04_converts_utc_sessions_and_loads_fixed_clock(store: Store) -> None:
    """S007/S008 UTC timestamps convert to IST; meta.now is fixed clock."""
    assert store.now.isoformat() == "2026-12-21T10:00:00+05:30"
    assert str(store.tz) == "Asia/Kolkata"
    assert store.sessions["S007"]["start"] == "2026-12-21T11:30:00+05:30"
    assert store.sessions["S008"]["start"] == "2026-12-20T18:00:00+05:30"


def test_n05_normalizes_null_and_empty_summaries(store: Store) -> None:
    """Null and empty-string family summaries normalize to None."""
    assert store.sessions["S011"]["summary_for_family"] is None
    assert store.sessions["S007"]["summary_for_family"] is None
    assert store.sessions["S006"]["summary_for_family"] == "Worked on talk structure."


def test_n06_rejects_conflicting_duplicate_invalid_date_dangling_and_collision(
    copied_data_dir: Path, tmp_path: Path
) -> None:
    """Startup fails cleanly on corrupt or ambiguous synthetic datasets."""
    log_path = tmp_path / "actions_log.jsonl"

    # 1. Conflicting duplicate session ID
    sessions_path = copied_data_dir / "sessions.json"
    sessions = json.loads(sessions_path.read_text(encoding="utf-8"))
    conflict = dict(sessions[0])
    conflict["duration_min"] = 99
    sessions.append(conflict)
    sessions_path.write_text(json.dumps(sessions), encoding="utf-8")
    with pytest.raises(DataLoadError, match="Conflicting duplicate"):
        Store(data_dir=copied_data_dir, log_path=log_path)

    # Restore valid sessions, test invalid date in progress_logs
    sessions.pop()
    sessions_path.write_text(json.dumps(sessions), encoding="utf-8")
    prog_path = copied_data_dir / "progress_logs.json"
    prog = json.loads(prog_path.read_text(encoding="utf-8"))
    orig_date = prog[0]["date"]
    prog[0]["date"] = "2026-02-30"
    prog_path.write_text(json.dumps(prog), encoding="utf-8")
    with pytest.raises(DataLoadError, match="Invalid calendar date"):
        Store(data_dir=copied_data_dir, log_path=log_path)

    # Restore date, test dangling student ref
    prog[0]["date"] = orig_date
    prog[0]["student_id"] = "ST999"
    prog_path.write_text(json.dumps(prog), encoding="utf-8")
    with pytest.raises(DataLoadError, match="Dangling student"):
        Store(data_dir=copied_data_dir, log_path=log_path)

    # Restore progress, test canonical ID collision in students
    prog[0]["student_id"] = "ST001"
    prog_path.write_text(json.dumps(prog), encoding="utf-8")
    students_path = copied_data_dir / "students.json"
    students = json.loads(students_path.read_text(encoding="utf-8"))
    dup_student = dict(students[0])
    dup_student["student_id"] = "st001"
    students.append(dup_student)
    students_path.write_text(json.dumps(students), encoding="utf-8")
    with pytest.raises(DataLoadError, match="Ambiguous canonical"):
        Store(data_dir=copied_data_dir, log_path=log_path)


def test_n07_original_files_unchanged(store: Store) -> None:
    """Original ASSIGNMENT.md and data/*.json checksums remain intact."""
    root = DEFAULT_DATA_DIR.parent
    assignment_hash = hashlib.sha256((root / "ASSIGNMENT.md").read_bytes()).hexdigest()
    assert assignment_hash == ORIGINAL_HASHES["ASSIGNMENT.md"]
    for filename, expected_hash in ORIGINAL_HASHES.items():
        if filename == "ASSIGNMENT.md":
            continue
        actual_hash = hashlib.sha256((DEFAULT_DATA_DIR / filename).read_bytes()).hexdigest()
        assert actual_hash == expected_hash, f"{filename} checksum changed"


def test_n08_ignores_system_clock(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Changing system clock / datetime.now does not affect store.now."""
    class _FakeDateTime(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return datetime(2099, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

    monkeypatch.setattr("app.store.datetime", _FakeDateTime, raising=False)
    monkeypatch.setattr("time.time", lambda: 4070908800.0)

    isolated = Store(data_dir=DEFAULT_DATA_DIR, log_path=tmp_path / "actions_log.jsonl")
    assert isolated.now.isoformat() == "2026-12-21T10:00:00+05:30"


def test_store_name_normalization_and_app_factory(app, store: Store) -> None:
    """Verify display name trimming, matching key normalization, and app factory."""
    assert store.students["ST011"]["name"] == "aarav khanna"
    assert normalize_name_key(store.students["ST011"]["name"]) == "aarav khanna"
    assert store.students["ST014"]["name"] == "Kiara D'Souza"
    assert len(store.students) == 15
    assert len(store.parents) == 15
    assert len(store.coaches) == 3
    assert len(store.roadmaps) == 14
    assert len(store.faqs) == 24
    assert app.state.store.now == store.now
