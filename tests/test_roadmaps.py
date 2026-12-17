"""Tests for get_roadmap."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import DEFAULT_DATA_DIR


def test_sc02_sample_call_get_roadmap(client: TestClient) -> None:
    """Sample call for get_roadmap matches sample_calls.json exactly."""
    samples = json.loads((DEFAULT_DATA_DIR / "sample_calls.json").read_text(encoding="utf-8"))
    sc02 = next(item for item in samples if item["tool"] == "get_roadmap")

    resp = client.post("/tools/get_roadmap", json=sc02["request"])
    assert resp.status_code == 200
    assert resp.json() == sc02["response"]


def test_rm01_authorized_multi_student_parent_access(client: TestClient) -> None:
    """Parent P004 can retrieve roadmaps for both ST005 and ST006."""
    for sid in ["ST005", "ST006"]:
        resp = client.post(
            "/tools/get_roadmap",
            json={"caller_id": "P004", "role": "parent", "args": {"student_id": sid}},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["data"]["student_id"] == sid
        assert set(body["data"].keys()) == {"student_id", "updated_at", "goals"}


def test_rm02_missing_roadmap_returns_not_found(client: TestClient) -> None:
    """Authorized access to ST015 (missing roadmap) returns not_found."""
    for caller_id, role in [("ST015", "teen"), ("P015", "parent"), ("C03", "coach")]:
        resp = client.post(
            "/tools/get_roadmap",
            json={"caller_id": caller_id, "role": role, "args": {"student_id": "ST015"}},
        )
        assert resp.status_code == 200
        assert resp.json()["ok"] is False
        assert resp.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    ("caller_id", "role"),
    [("ST002", "teen"), ("P002", "parent"), ("C01", "coach")],
)
def test_rm03_newer_contradictory_log_returns_needs_clarification(
    client: TestClient, caller_id: str, role: str
) -> None:
    """Contradiction between ST002 done milestone and newer L057 returns needs_clarification."""
    resp = client.post(
        "/tools/get_roadmap",
        json={"caller_id": caller_id, "role": role, "args": {"student_id": "ST002"}},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is False
    assert body["error"]["code"] == "needs_clarification"
    msg = body["error"]["message"]
    assert "Build the first prototype" in msg
    assert "2026-12-18" in msg


def test_rm04_overdue_older_or_generic_logs_do_not_trigger_contradiction(
    copied_data_dir: Path, tmp_path: Path
) -> None:
    """Overdue milestones, older logs, and generic wording are not treated as contradictions."""
    # ST004 has no contradiction in original data (even if milestones are overdue relative to meta.now)
    app = create_app(data_dir=copied_data_dir, log_path=tmp_path / "actions_log.jsonl")
    client = TestClient(app)
    resp = client.post(
        "/tools/get_roadmap",
        json={"caller_id": "ST004", "role": "teen", "args": {"student_id": "ST004"}},
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True

    # Add an older contradictory log (before roadmap updated_at) + a newer generic log for ST001
    prog_path = copied_data_dir / "progress_logs.json"
    prog = json.loads(prog_path.read_text(encoding="utf-8"))
    prog.append(
        {
            "log_id": "L901",
            "student_id": "ST001",
            "date": "2026-11-15",
            "text": "'Shortlist three career paths' is still pending.",
            "logged_by": "C01",
        }
    )
    prog.append(
        {
            "log_id": "L902",
            "student_id": "ST001",
            "date": "2026-12-19",
            "text": "Waiting for mentor feedback on general progress.",
            "logged_by": "C01",
        }
    )
    prog_path.write_text(json.dumps(prog), encoding="utf-8")

    app2 = create_app(data_dir=copied_data_dir, log_path=tmp_path / "actions_log2.jsonl")
    client2 = TestClient(app2)
    resp2 = client2.post(
        "/tools/get_roadmap",
        json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001"}},
    )
    assert resp2.status_code == 200
    assert resp2.json()["ok"] is True


def test_rm05_empty_goals_roadmap_returns_empty_goals_not_missing(
    copied_data_dir: Path, tmp_path: Path
) -> None:
    """A roadmap explicitly recorded with empty goals returns empty goals list."""
    roadmaps_path = copied_data_dir / "roadmaps.json"
    roadmaps = json.loads(roadmaps_path.read_text(encoding="utf-8"))
    roadmaps.append({"student_id": "ST015", "updated_at": "2026-12-10", "goals": []})
    roadmaps_path.write_text(json.dumps(roadmaps), encoding="utf-8")

    app = create_app(data_dir=copied_data_dir, log_path=tmp_path / "actions_log.jsonl")
    client = TestClient(app)
    resp = client.post(
        "/tools/get_roadmap",
        json={"caller_id": "ST015", "role": "teen", "args": {"student_id": "ST015"}},
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "ok": True,
        "data": {"student_id": "ST015", "updated_at": "2026-12-10", "goals": []},
    }


def test_rm06_completed_milestone_with_pending_mentor_feedback_is_not_contradiction(
    copied_data_dir: Path, tmp_path: Path
) -> None:
    """A newer log noting pending mentor feedback on a done milestone is not a contradiction."""
    prog_path = copied_data_dir / "progress_logs.json"
    prog = json.loads(prog_path.read_text(encoding="utf-8"))
    prog.append(
        {
            "log_id": "L903",
            "student_id": "ST001",
            "date": "2026-12-19",
            "text": "Completed 'Shortlist three career paths'; mentor feedback is pending.",
            "logged_by": "C01",
        }
    )
    prog.append(
        {
            "log_id": "L904",
            "student_id": "ST001",
            "date": "2026-12-20",
            "text": "Interview two professionals — pending mentor feedback.",
            "logged_by": "C01",
        }
    )
    prog_path.write_text(json.dumps(prog), encoding="utf-8")

    app = create_app(data_dir=copied_data_dir, log_path=tmp_path / "actions_log.jsonl")
    client = TestClient(app)
    resp = client.post(
        "/tools/get_roadmap",
        json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001"}},
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
