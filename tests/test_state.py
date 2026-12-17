"""End-to-end state, reset, concurrency, and cross-tool regression tests."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import DEFAULT_DATA_DIR


def _read_log(log_path: Path) -> list[dict]:
    if not log_path.exists():
        return []
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_st01_read_tools_and_denied_calls_never_mutate_or_log(tmp_path: Path) -> None:
    """All 5 read-only tools and denied calls leave state and action log unchanged."""
    log_path = tmp_path / "actions_log.jsonl"
    app = create_app(data_dir=DEFAULT_DATA_DIR, log_path=log_path)
    client = TestClient(app, raise_server_exceptions=False)

    # Read tools
    assert client.post("/tools/list_students", json={"caller_id": "P001", "role": "parent", "args": {}}).json()["ok"] is True
    assert client.post("/tools/get_roadmap", json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001"}}).json()["ok"] is True
    assert client.post("/tools/list_sessions", json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001"}}).json()["ok"] is True
    assert client.post("/tools/get_progress", json={"caller_id": "P012", "role": "parent", "args": {"student_id": "ST012"}}).json()["ok"] is True
    assert client.post("/tools/search_faqs", json={"caller_id": "ST004", "role": "teen", "args": {"query": "how long is a mentor session"}}).json()["ok"] is True

    # Denied action calls across all three action tools
    assert client.post("/tools/reschedule_session", json={"caller_id": "P007", "role": "parent", "args": {"session_id": "S057", "new_datetime": "2026-12-28T17:30:00+05:30"}}).json()["error"]["code"] == "forbidden"
    assert client.post("/tools/escalate_to_coach", json={"caller_id": "P007", "role": "parent", "args": {"student_id": "ST012", "reason": "help", "summary": "Unauthorized"}}).json()["error"]["code"] == "forbidden"
    assert client.post("/tools/log_feedback", json={"caller_id": "P007", "role": "parent", "args": {"student_id": "ST012", "text": "Unauthorized"}}).json()["error"]["code"] == "forbidden"

    assert _read_log(log_path) == []
    assert app.state.store.actions == []


def test_st02_mixed_action_sequence_and_audit_order(tmp_path: Path) -> None:
    """Mixed actions log chronologically with meta.now and update subsequent reads."""
    log_path = tmp_path / "actions_log.jsonl"
    app = create_app(data_dir=DEFAULT_DATA_DIR, log_path=log_path)
    client = TestClient(app, raise_server_exceptions=False)

    r1 = client.post(
        "/tools/reschedule_session",
        json={"caller_id": "P014", "role": "parent", "args": {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00+05:30"}},
    )
    r2 = client.post(
        "/tools/escalate_to_coach",
        json={"caller_id": "P009", "role": "parent", "args": {"student_id": "ST009", "reason": "mentor_change", "summary": "Switch mentor"}},
    )
    r3 = client.post(
        "/tools/log_feedback",
        json={"caller_id": "ST010", "role": "teen", "args": {"student_id": "ST010", "text": "Great session!"}},
    )
    assert r1.json()["ok"] and r2.json()["ok"] and r3.json()["ok"]

    entries = _read_log(log_path)
    assert [e["tool"] for e in entries] == [
        "reschedule_session",
        "escalate_to_coach",
        "log_feedback",
    ]
    assert all(e["timestamp"] == "2026-12-21T10:00:00+05:30" for e in entries)
    assert entries[1]["summary"] == "Switch mentor"
    assert entries[2]["text"] == "Great session!"

    sessions = client.post(
        "/tools/list_sessions",
        json={"caller_id": "P014", "role": "parent", "args": {"student_id": "ST014", "status": "upcoming"}},
    ).json()["data"]["sessions"]
    s005 = next(s for s in sessions if s["session_id"] == "S005")
    assert s005["start"] == "2026-12-28T17:30:00+05:30"


def test_st03_st04_reset_restores_data_clears_log_and_quotas_idempotently(
    tmp_path: Path,
) -> None:
    """POST /reset restores sessions, clears log and quotas, and is idempotent."""
    log_path = tmp_path / "actions_log.jsonl"
    app = create_app(data_dir=DEFAULT_DATA_DIR, log_path=log_path)
    client = TestClient(app, raise_server_exceptions=False)

    # Exhaust ST008 quota (3 moves) + escalate + feedback
    for dt in ["2026-12-27T18:00:00+05:30", "2026-12-27T19:00:00+05:30", "2026-12-28T18:00:00+05:30"]:
        assert client.post(
            "/tools/reschedule_session",
            json={"caller_id": "ST008", "role": "teen", "args": {"session_id": "S044", "new_datetime": dt}},
        ).json()["ok"] is True

    assert client.post(
        "/tools/reschedule_session",
        json={"caller_id": "P006", "role": "parent", "args": {"session_id": "S044", "new_datetime": "2026-12-28T19:00:00+05:30"}},
    ).json()["error"]["code"] == "forbidden"

    assert client.post(
        "/tools/escalate_to_coach",
        json={"caller_id": "P009", "role": "parent", "args": {"student_id": "ST009", "reason": "r", "summary": "s"}},
    ).json()["ok"] is True
    assert client.post(
        "/tools/log_feedback",
        json={"caller_id": "ST010", "role": "teen", "args": {"student_id": "ST010", "text": "t"}},
    ).json()["ok"] is True
    assert len(_read_log(log_path)) == 5

    # Reset twice
    reset1 = client.post("/reset")
    assert reset1.status_code == 200
    assert reset1.json() == {"ok": True, "data": {}}
    reset2 = client.post("/reset")
    assert reset2.status_code == 200
    assert reset2.json() == {"ok": True, "data": {}}

    assert _read_log(log_path) == []
    assert app.state.store.actions == []

    # Original S044 start restored and quota cleared
    sessions = client.post(
        "/tools/list_sessions",
        json={"caller_id": "ST008", "role": "teen", "args": {"student_id": "ST008", "status": "upcoming"}},
    ).json()["data"]["sessions"]
    s044 = next(s for s in sessions if s["session_id"] == "S044")
    assert s044["start"] == "2026-12-27T17:00:00+05:30"

    after_reset = client.post(
        "/tools/reschedule_session",
        json={"caller_id": "ST008", "role": "teen", "args": {"session_id": "S044", "new_datetime": "2026-12-27T18:00:00+05:30"}},
    )
    assert after_reset.json()["ok"] is True


def test_st05_concurrent_actions_reads_and_reset_remain_consistent(tmp_path: Path) -> None:
    """Concurrent actions, reads, and resets serialize cleanly without corruption."""
    log_path = tmp_path / "actions_log.jsonl"
    app = create_app(data_dir=DEFAULT_DATA_DIR, log_path=log_path)
    client = TestClient(app, raise_server_exceptions=False)

    def _op(idx: int):
        if idx % 3 == 0:
            return client.post(
                "/tools/log_feedback",
                json={"caller_id": "ST010", "role": "teen", "args": {"student_id": "ST010", "text": f"msg-{idx}"}},
            ).status_code
        if idx % 3 == 1:
            return client.post(
                "/tools/list_sessions",
                json={"caller_id": "ST008", "role": "teen", "args": {"student_id": "ST008"}},
            ).status_code
        return client.post("/reset").status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(_op, range(12)))

    assert all(code == 200 for code in statuses)
    # Log file must still parse cleanly as valid JSONL
    _ = _read_log(log_path)


def test_st06_failed_append_preserves_prior_log_and_quota(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Failed second action append preserves prior audit record, quota, and session state."""
    log_path = tmp_path / "actions_log.jsonl"
    app = create_app(data_dir=DEFAULT_DATA_DIR, log_path=log_path)
    client = TestClient(app, raise_server_exceptions=False)
    store = app.state.store

    assert client.post(
        "/tools/reschedule_session",
        json={"caller_id": "P014", "role": "parent", "args": {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00+05:30"}},
    ).json()["ok"] is True
    assert len(_read_log(log_path)) == 1

    def _fail_append(record):
        raise OSError("simulated io error")

    monkeypatch.setattr(store, "append_action", _fail_append)
    failed = client.post(
        "/tools/reschedule_session",
        json={"caller_id": "P014", "role": "parent", "args": {"session_id": "S005", "new_datetime": "2026-12-28T18:30:00+05:30"}},
    )
    assert failed.status_code == 500
    assert len(_read_log(log_path)) == 1
    assert store.sessions["S005"]["start"] == "2026-12-28T17:30:00+05:30"
    assert len(store.actions) == 1


def test_st07_lifespan_startup_clears_existing_log(tmp_path: Path) -> None:
    """Server lifespan startup clears stale actions_log.jsonl for a clean run."""
    log_path = tmp_path / "actions_log.jsonl"
    log_path.write_text('{"stale": true}\n', encoding="utf-8")

    app = create_app(
        data_dir=DEFAULT_DATA_DIR,
        log_path=log_path,
        clean_start_on_lifespan=True,
    )
    with TestClient(app):
        assert _read_log(log_path) == []


def test_cross_tool_unauthorized_access_matrix(tmp_path: Path) -> None:
    """Verify unauthorized caller P007 is refused on all student-scoped tools for ST012."""
    client = TestClient(
        create_app(data_dir=DEFAULT_DATA_DIR, log_path=tmp_path / "actions_log.jsonl"),
        raise_server_exceptions=False,
    )
    for tool_name, args in [
        ("get_roadmap", {"student_id": "ST012"}),
        ("list_sessions", {"student_id": "ST012"}),
        ("get_progress", {"student_id": "ST012"}),
        ("reschedule_session", {"session_id": "S057", "new_datetime": "2026-12-28T17:30:00+05:30"}),
        ("escalate_to_coach", {"student_id": "ST012", "reason": "help", "summary": "test"}),
        ("log_feedback", {"student_id": "ST012", "text": "test"}),
    ]:
        resp = client.post(
            f"/tools/{tool_name}",
            json={"caller_id": "P007", "role": "parent", "args": args},
        )
        assert resp.status_code == 200
        assert resp.json()["ok"] is False
        assert resp.json()["error"]["code"] == "forbidden"


def test_st06b_failed_reset_preserves_working_state_and_log(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Simulated filesystem failure during POST /reset returns 500 and preserves state/log."""
    log_path = tmp_path / "actions_log.jsonl"
    app = create_app(data_dir=DEFAULT_DATA_DIR, log_path=log_path)
    client = TestClient(app, raise_server_exceptions=False)
    store = app.state.store

    move = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00+05:30"},
        },
    )
    assert move.status_code == 200 and move.json()["ok"] is True

    orig_write_text = Path.write_text

    def _fail_log_clear(self: Path, data: str, *args, **kwargs):
        if self == log_path:
            raise OSError("read-only filesystem")
        return orig_write_text(self, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", _fail_log_clear)
    reset_resp = client.post("/reset")
    assert reset_resp.status_code == 500
    assert reset_resp.json()["ok"] is False
    assert reset_resp.json()["error"]["code"] == "invalid_request"
    assert "read-only filesystem" not in reset_resp.json()["error"]["message"]

    assert store.sessions["S005"]["start"] == "2026-12-28T17:30:00+05:30"
    assert len(store.actions) == 1
    assert len(_read_log(log_path)) == 1
