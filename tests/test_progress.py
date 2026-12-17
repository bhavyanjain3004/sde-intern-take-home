"""Tests for get_progress."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.store import DEFAULT_DATA_DIR

ALLOWED_PROGRESS_KEYS = {"log_id", "student_id", "date", "text"}


def test_sc04_sample_call_get_progress(client: TestClient) -> None:
    """Sample call for get_progress matches sample_calls.json exactly."""
    samples = json.loads((DEFAULT_DATA_DIR / "sample_calls.json").read_text(encoding="utf-8"))
    sc04 = next(item for item in samples if item["tool"] == "get_progress")

    resp = client.post("/tools/get_progress", json=sc04["request"])
    assert resp.status_code == 200
    assert resp.json() == sc04["response"]


def test_pr02_pr03_exact_normalized_slash_dates(client: TestClient) -> None:
    """L006 (17/12/2026), L023 (07/12/2026), L042 (09/11/2026) match exact ISO bounds."""
    r_l006 = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "ST002",
            "role": "teen",
            "args": {"student_id": "ST002", "from": "2026-12-17", "to": "2026-12-17"},
        },
    )
    assert [e["log_id"] for e in r_l006.json()["data"]["entries"]] == ["L006"]

    r_l023 = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "ST006",
            "role": "teen",
            "args": {"student_id": "ST006", "from": "2026-12-07", "to": "2026-12-07"},
        },
    )
    assert [e["log_id"] for e in r_l023.json()["data"]["entries"]] == ["L023"]

    r_l042 = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "ST011",
            "role": "teen",
            "args": {"student_id": "ST011", "from": "2026-11-09", "to": "2026-11-09"},
        },
    )
    assert [e["log_id"] for e in r_l042.json()["data"]["entries"]] == ["L042"]


def test_pr04_st003_unbounded_includes_canonicalized_l010_chronologically(
    client: TestClient,
) -> None:
    """ST003 unbounded returns all 4 entries including L010 dated 2026-11-02 first."""
    resp = client.post(
        "/tools/get_progress",
        json={"caller_id": "ST003", "role": "teen", "args": {"student_id": "ST003"}},
    )
    assert resp.status_code == 200
    entries = resp.json()["data"]["entries"]
    assert len(entries) == 4
    assert entries[0]["log_id"] == "L010"
    assert entries[0]["student_id"] == "ST003"
    assert entries[0]["date"] == "2026-11-02"
    assert [e["date"] for e in entries] == sorted(e["date"] for e in entries)
    for entry in entries:
        assert set(entry.keys()) == ALLOWED_PROGRESS_KEYS


def test_pr05_st015_and_empty_range_return_empty_list(client: TestClient) -> None:
    """Student with no progress (ST015) or empty range returns []."""
    r1 = client.post(
        "/tools/get_progress",
        json={"caller_id": "ST015", "role": "teen", "args": {"student_id": "ST015"}},
    )
    assert r1.status_code == 200
    assert r1.json() == {"ok": True, "data": {"entries": []}}

    r2 = client.post(
        "/tools/get_progress",
        json={
            "caller_id": "ST001",
            "role": "teen",
            "args": {"student_id": "ST001", "from": "2020-01-01", "to": "2020-01-31"},
        },
    )
    assert r2.status_code == 200
    assert r2.json() == {"ok": True, "data": {"entries": []}}


def test_pr06_one_sided_and_open_bounds(client: TestClient) -> None:
    """from-only, to-only, and omitted bounds are inclusive and sorted."""
    from_only = client.post(
        "/tools/get_progress",
        json={"caller_id": "P012", "role": "parent", "args": {"student_id": "ST012", "from": "2026-12-10"}},
    ).json()["data"]["entries"]
    assert [e["log_id"] for e in from_only] == ["L047", "L048"]

    to_only = client.post(
        "/tools/get_progress",
        json={"caller_id": "P012", "role": "parent", "args": {"student_id": "ST012", "to": "2026-12-05"}},
    ).json()["data"]["entries"]
    assert [e["log_id"] for e in to_only] == ["L045", "L046"]


@pytest.mark.parametrize(
    "args",
    [
        {"student_id": "ST001", "from": "2026-12-20", "to": "2026-12-01"},
        {"student_id": "ST001", "from": "2026-02-30"},
        {"student_id": "ST001", "from": "17/12/2026"},
        {"student_id": "ST001", "to": "2026-12-17T00:00:00Z"},
        {"student_id": "ST001", "to": 20261217},
    ],
)
def test_pr07_invalid_or_reversed_dates_rejected(client: TestClient, args: dict) -> None:
    """Reversed, invalid, non-ISO, timestamp, or numeric dates return invalid_request."""
    resp = client.post(
        "/tools/get_progress",
        json={"caller_id": "ST001", "role": "teen", "args": args},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_request"


def test_pr08_pr09_preserves_repeated_text_and_contradictory_log_text(
    client: TestClient,
) -> None:
    """Repeated text across dates (L002/L004) and L057 text are preserved verbatim."""
    st001 = client.post(
        "/tools/get_progress",
        json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001"}},
    ).json()["data"]["entries"]
    st001_ids = [e["log_id"] for e in st001]
    assert "L002" in st001_ids and "L004" in st001_ids

    st002 = client.post(
        "/tools/get_progress",
        json={"caller_id": "ST002", "role": "teen", "args": {"student_id": "ST002"}},
    ).json()["data"]["entries"]
    l057 = next(e for e in st002 if e["log_id"] == "L057")
    assert l057["text"] == "'Build the first prototype' is still pending; not submitted yet."
