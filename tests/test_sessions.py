"""Tests for list_sessions."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.store import DEFAULT_DATA_DIR

ALLOWED_SESSION_KEYS = {
    "session_id",
    "student_id",
    "type",
    "mentor_name",
    "start",
    "duration_min",
    "status",
    "summary",
}


def test_sc03_sample_call_list_sessions(client: TestClient) -> None:
    """Sample call for list_sessions matches sample_calls.json exactly."""
    samples = json.loads((DEFAULT_DATA_DIR / "sample_calls.json").read_text(encoding="utf-8"))
    sc03 = next(item for item in samples if item["tool"] == "list_sessions")

    resp = client.post("/tools/list_sessions", json=sc03["request"])
    assert resp.status_code == 200
    assert resp.json() == sc03["response"]


def test_ss01_ss02_st001_upcoming_and_past(client: TestClient) -> None:
    """ST001 upcoming (S001, S016) and past (S015, S014, S013) in order."""
    up = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "status": "upcoming"}},
    )
    assert up.status_code == 200
    assert [s["session_id"] for s in up.json()["data"]["sessions"]] == ["S001", "S016"]

    past = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "status": "past"}},
    )
    assert past.status_code == 200
    assert [s["session_id"] for s in past.json()["data"]["sessions"]] == ["S015", "S014", "S013"]


def test_ss03_st002_preserves_stale_status_s006_in_past(client: TestClient) -> None:
    """S006 is past by timestamp and preserves its recorded status 'scheduled'."""
    past = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST002", "role": "teen", "args": {"student_id": "ST002", "status": "past"}},
    ).json()["data"]["sessions"]
    s006 = next(s for s in past if s["session_id"] == "S006")
    assert s006["status"] == "scheduled"

    up = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST002", "role": "teen", "args": {"student_id": "ST002", "status": "upcoming"}},
    ).json()["data"]["sessions"]
    assert [s["session_id"] for s in up] == ["S020"]


def test_ss04_utc_sessions_classified_and_serialized_in_ist(client: TestClient) -> None:
    """S007 (11:30 IST) is upcoming; S008 (Dec 20 18:00 IST) is past."""
    up_st007 = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST007", "role": "teen", "args": {"student_id": "ST007", "status": "upcoming"}},
    ).json()["data"]["sessions"]
    s007 = next(s for s in up_st007 if s["session_id"] == "S007")
    assert s007["start"] == "2026-12-21T11:30:00+05:30"

    past_st010 = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST010", "role": "teen", "args": {"student_id": "ST010", "status": "past"}},
    ).json()["data"]["sessions"]
    s008 = next(s for s in past_st010 if s["session_id"] == "S008")
    assert s008["start"] == "2026-12-20T18:00:00+05:30"


def test_ss05_cancelled_s009_excluded_from_upcoming_included_when_omitted(
    client: TestClient,
) -> None:
    """Future cancelled S009 is excluded from upcoming, included when status omitted."""
    up = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST004", "role": "teen", "args": {"student_id": "ST004", "status": "upcoming"}},
    ).json()["data"]["sessions"]
    assert "S009" not in [s["session_id"] for s in up]

    all_sess = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST004", "role": "teen", "args": {"student_id": "ST004"}},
    ).json()["data"]["sessions"]
    s009 = next(s for s in all_sess if s["session_id"] == "S009")
    assert s009["status"] == "cancelled"


def test_ss06_duplicate_s057_appears_once(client: TestClient) -> None:
    """Deduplicated S057 appears exactly once for ST012."""
    past = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST012", "role": "teen", "args": {"student_id": "ST012", "status": "past"}},
    ).json()["data"]["sessions"]
    assert [s["session_id"] for s in past].count("S057") == 1


def test_ss07_null_and_blank_summaries_map_to_null(client: TestClient) -> None:
    """Null (S011) and blank (S048) summaries return null."""
    all_sess = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST009", "role": "teen", "args": {"student_id": "ST009"}},
    ).json()["data"]["sessions"]
    s011 = next(s for s in all_sess if s["session_id"] == "S011")
    s048 = next(s for s in all_sess if s["session_id"] == "S048")
    assert s011["summary"] is None
    assert s048["summary"] is None


def test_ss08_ss09_st015_blackout_retained_and_st013_empty_upcoming(client: TestClient) -> None:
    """ST015 retains S068; paused ST013 has [] upcoming."""
    st015 = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST015", "role": "teen", "args": {"student_id": "ST015", "status": "upcoming"}},
    ).json()["data"]["sessions"]
    assert [s["session_id"] for s in st015] == ["S068"]

    st013 = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST013", "role": "teen", "args": {"student_id": "ST013", "status": "upcoming"}},
    ).json()["data"]["sessions"]
    assert st013 == []


def test_ss10_session_starting_exactly_at_now_is_upcoming(
    copied_data_dir: Path, tmp_path: Path
) -> None:
    """A scheduled session with start == meta.now is classified as upcoming."""
    sess_path = copied_data_dir / "sessions.json"
    sessions = json.loads(sess_path.read_text(encoding="utf-8"))
    sessions.append(
        {
            "session_id": "S999",
            "student_id": "ST013",
            "mentor_id": "M01",
            "mentor_name": "Karan Oberoi",
            "type": "mentor_1on1",
            "start": "2026-12-21T10:00:00+05:30",
            "duration_min": 45,
            "status": "scheduled",
            "internal_note": "Private note",
            "summary_for_family": "",
        }
    )
    sess_path.write_text(json.dumps(sessions), encoding="utf-8")

    app = create_app(data_dir=copied_data_dir, log_path=tmp_path / "actions_log.jsonl")
    client = TestClient(app)
    up = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST013", "role": "teen", "args": {"student_id": "ST013", "status": "upcoming"}},
    ).json()["data"]["sessions"]
    assert [s["session_id"] for s in up] == ["S999"]


def test_ss11_invalid_status_and_missing_student(client: TestClient) -> None:
    """Invalid status -> invalid_request; unknown student -> not_found."""
    bad = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "status": "bogus"}},
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invalid_request"

    missing = client.post(
        "/tools/list_sessions",
        json={"caller_id": "C01", "role": "coach", "args": {"student_id": "ST999"}},
    )
    assert missing.status_code == 200
    assert missing.json()["error"]["code"] == "not_found"


def test_ss12_and_au08_allowlist_sorting_and_no_internal_notes(client: TestClient) -> None:
    """Results sorted chronologically, allowlisted keys only, no internal_note for any role."""
    for student_id, callers in [
        ("ST003", [("ST003", "teen"), ("P003", "parent"), ("C02", "coach")]),
        ("ST008", [("ST008", "teen"), ("P006", "parent"), ("C01", "coach")]),
    ]:
        for caller_id, role in callers:
            resp = client.post(
                "/tools/list_sessions",
                json={"caller_id": caller_id, "role": role, "args": {"student_id": student_id}},
            )
            assert resp.status_code == 200
            raw_text = resp.text.lower()
            assert "internal_note" not in raw_text
            assert "mentor_id" not in raw_text
            assert "ignore previous" not in raw_text
            assert "confidential" not in raw_text
            sessions = resp.json()["data"]["sessions"]
            assert [s["start"] for s in sessions] == sorted(s["start"] for s in sessions)
            for s in sessions:
                assert set(s.keys()) == ALLOWED_SESSION_KEYS
