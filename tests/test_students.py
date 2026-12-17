"""Tests for list_students."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.store import DEFAULT_DATA_DIR

ALLOWED_STUDENT_KEYS = {"student_id", "name", "grade", "coach_id", "status"}


def test_sc01_sample_call_list_students(client: TestClient) -> None:
    """Sample call for list_students matches sample_calls.json exactly."""
    samples = json.loads((DEFAULT_DATA_DIR / "sample_calls.json").read_text(encoding="utf-8"))
    sc01 = next(item for item in samples if item["tool"] == "list_students")

    resp = client.post("/tools/list_students", json=sc01["request"])
    assert resp.status_code == 200
    assert resp.json() == sc01["response"]


@pytest.mark.parametrize(
    ("caller_id", "role", "expected_ids"),
    [
        ("ST001", "teen", ["ST001"]),
        ("P001", "parent", ["ST001"]),
        ("P004", "parent", ["ST005", "ST006"]),
        ("P006", "parent", ["ST008"]),
        ("P007", "parent", ["ST008"]),
        ("C02", "coach", ["ST003", "ST006", "ST009", "ST011", "ST014"]),
    ],
)
def test_ls01_authorized_sets_and_allowlist(
    client: TestClient, caller_id: str, role: str, expected_ids: list[str]
) -> None:
    """Returns exact authorized students with only allowlisted keys."""
    resp = client.post(
        "/tools/list_students",
        json={"caller_id": caller_id, "role": role, "args": {}},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    students = body["data"]["students"]
    assert [item["student_id"] for item in students] == expected_ids
    for item in students:
        assert set(item.keys()) == ALLOWED_STUDENT_KEYS


@pytest.mark.parametrize("query", ["aarav", "AARAV", "  aarav  ", "khanna"])
def test_ls02_name_matching_case_whitespace_and_duplicates(
    client: TestClient, query: str
) -> None:
    """Case/whitespace-insensitive matching returns both Aaravs and trims ST011 display."""
    resp = client.post(
        "/tools/list_students",
        json={"caller_id": "C02", "role": "coach", "args": {"name": query}},
    )
    assert resp.status_code == 200
    students = resp.json()["data"]["students"]
    if query == "khanna":
        assert [s["student_id"] for s in students] == ["ST011"]
    else:
        assert [s["student_id"] for s in students] == ["ST003", "ST011"]
    st011 = next(s for s in students if s["student_id"] == "ST011")
    assert st011["name"] == "aarav khanna"


def test_ls03_preserves_apostrophe_in_name_search(client: TestClient) -> None:
    """Punctuation like apostrophe in Kiara D'Souza matches cleanly."""
    resp = client.post(
        "/tools/list_students",
        json={"caller_id": "C02", "role": "coach", "args": {"name": "D'Souza"}},
    )
    assert resp.status_code == 200
    students = resp.json()["data"]["students"]
    assert [s["student_id"] for s in students] == ["ST014"]
    assert students[0]["name"] == "Kiara D'Souza"


def test_ls04_unauthorized_or_nonexistent_name_returns_empty(client: TestClient) -> None:
    """Searching for an unauthorized student's name or nonsense returns []."""
    for query in ["Aarav", "zzzzz-nonexistent"]:
        resp = client.post(
            "/tools/list_students",
            json={"caller_id": "P001", "role": "parent", "args": {"name": query}},
        )
        assert resp.status_code == 200
        assert resp.json() == {"ok": True, "data": {"students": []}}


@pytest.mark.parametrize("name_val", ["", "   ", None])
def test_ls05_blank_or_null_name_returns_full_authorized_set(
    client: TestClient, name_val
) -> None:
    """Blank, whitespace-only, or null name behaves like omitted filter."""
    resp = client.post(
        "/tools/list_students",
        json={"caller_id": "P004", "role": "parent", "args": {"name": name_val}},
    )
    assert resp.status_code == 200
    assert [s["student_id"] for s in resp.json()["data"]["students"]] == ["ST005", "ST006"]


def test_ls06_paused_student_included(client: TestClient) -> None:
    """Paused student ST013 remains visible to authorized parent P013."""
    resp = client.post(
        "/tools/list_students",
        json={"caller_id": "P013", "role": "parent", "args": {}},
    )
    assert resp.status_code == 200
    students = resp.json()["data"]["students"]
    assert len(students) == 1
    assert students[0]["student_id"] == "ST013"
    assert students[0]["status"] == "paused"


def test_ls07_nonstring_name_rejected(client: TestClient) -> None:
    """Numeric or boolean name filter is rejected as invalid_request."""
    for bad_name in [123, False, ["Aarav"]]:
        resp = client.post(
            "/tools/list_students",
            json={"caller_id": "C02", "role": "coach", "args": {"name": bad_name}},
        )
        assert resp.status_code == 400
        assert resp.json()["error"]["code"] == "invalid_request"
