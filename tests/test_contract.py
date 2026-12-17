"""Tests for request/response contract, schema validation, and catalog."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.registry import TOOL_REGISTRY
from app.store import DEFAULT_DATA_DIR

SAMPLE_CALLS = json.loads((DEFAULT_DATA_DIR / "sample_calls.json").read_text(encoding="utf-8"))


def _assert_error_envelope(resp, expected_code: str) -> dict:
    body = resp.json()
    assert set(body.keys()) == {"ok", "error"}
    assert body["ok"] is False
    assert set(body["error"].keys()) == {"code", "message"}
    assert body["error"]["code"] == expected_code
    assert isinstance(body["error"]["message"], str)
    assert body["error"]["message"].strip()
    return body


@pytest.mark.parametrize("sample", SAMPLE_CALLS, ids=[s["tool"] for s in SAMPLE_CALLS])
def test_c01_sample_calls_end_to_end(tmp_path: Path, sample: dict) -> None:
    """Every entry in sample_calls.json passes independently on a fresh app."""
    app = create_app(data_dir=DEFAULT_DATA_DIR, log_path=tmp_path / "actions_log.jsonl")
    client = TestClient(app, raise_server_exceptions=False)
    tool = sample["tool"]
    resp = client.post(f"/tools/{tool}", json=sample["request"])
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True

    expected = sample["response"]
    if tool == "search_faqs":
        assert body["data"]["results"][0] == expected["data"]["results"][0]
    elif tool == "escalate_to_coach":
        task = body["data"]["task"]
        exp_task = expected["data"]["task"]
        assert set(task.keys()) == set(exp_task.keys())
        assert isinstance(task["task_id"], str) and task["task_id"]
        assert task["student_id"] == exp_task["student_id"]
        assert task["coach_id"] == exp_task["coach_id"]
        assert task["reason"] == exp_task["reason"]
    elif tool == "log_feedback":
        fb = body["data"]["feedback"]
        exp_fb = expected["data"]["feedback"]
        assert set(fb.keys()) == set(exp_fb.keys())
        assert isinstance(fb["feedback_id"], str) and fb["feedback_id"]
        assert fb["student_id"] == exp_fb["student_id"]
    else:
        assert body == expected


def test_c02_get_tools_catalog_shape(client: TestClient) -> None:
    """GET /tools returns 8 tool definitions with descriptions and parameter schemas."""
    resp = client.get("/tools")
    assert resp.status_code == 200
    catalog = resp.json()
    assert isinstance(catalog, list)
    assert len(catalog) == 8
    names = [item["name"] for item in catalog]
    assert names == list(TOOL_REGISTRY.keys())
    by_name = {item["name"]: item for item in catalog}
    for item in catalog:
        assert set(item.keys()) == {"name", "description", "parameters"}
        assert isinstance(item["description"], str) and len(item["description"]) > 20
        assert isinstance(item["parameters"], dict)
        assert item["parameters"].get("type") == "object"
    assert "no notification" in by_name["reschedule_session"]["description"].lower()
    assert "does not notify" in by_name["escalate_to_coach"]["description"].lower()
    assert "without sending any messages" in by_name["log_feedback"]["description"].lower()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"role": "parent", "args": {}},
        {"caller_id": "P001", "args": {}},
        {"caller_id": "P001", "role": "parent"},
        {"caller_id": "P001", "role": "parent", "args": None},
        {"caller_id": "P001", "role": "parent", "args": []},
        {"caller_id": "P001", "role": "parent", "args": "bad"},
        {"caller_id": "P001", "role": "parent", "args": {}, "extra": 1},
        [],
        "not-an-object",
    ],
)
def test_c03_invalid_envelope_shapes(client: TestClient, payload) -> None:
    """Missing or wrong-typed envelope fields return invalid_request."""
    resp = client.post("/tools/list_students", json=payload)
    assert resp.status_code == 400
    _assert_error_envelope(resp, "invalid_request")


@pytest.mark.parametrize(
    ("tool_name", "payload"),
    [
        ("list_students", {"caller_id": "P001", "role": "admin", "args": {}}),
        ("list_students", {"caller_id": 123, "role": "parent", "args": {}}),
        ("list_students", {"caller_id": True, "role": "parent", "args": {}}),
        ("list_students", {"caller_id": "   ", "role": "parent", "args": {}}),
        ("list_students", {"caller_id": "P001", "role": "parent", "args": {"name": 123}}),
        ("list_students", {"caller_id": "P001", "role": "parent", "args": {"unknown": "x"}}),
        ("get_roadmap", {"caller_id": "ST001", "role": "teen", "args": {}}),
        ("get_roadmap", {"caller_id": "ST001", "role": "teen", "args": {"student_id": True}}),
        ("list_sessions", {"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "status": "all"}}),
        ("get_progress", {"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "from": 20261201}}),
        ("get_progress", {"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "from_date": "2026-12-01"}}),
        ("search_faqs", {"caller_id": "ST001", "role": "teen", "args": {"query": "   "}}),
        ("reschedule_session", {"caller_id": "P014", "role": "parent", "args": {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00"}}),
        ("escalate_to_coach", {"caller_id": "P009", "role": "parent", "args": {"student_id": "ST009", "reason": "mentor_change", "summary": "  "}}),
        ("log_feedback", {"caller_id": "ST010", "role": "teen", "args": {"student_id": "ST010", "text": 999}}),
    ],
)
def test_c04_invalid_types_roles_and_args(
    client: TestClient, tool_name: str, payload: dict
) -> None:
    """Unknown roles, non-string IDs/bools, missing/extra args return invalid_request."""
    resp = client.post(f"/tools/{tool_name}", json=payload)
    assert resp.status_code == 400
    _assert_error_envelope(resp, "invalid_request")


@pytest.mark.parametrize("path", ["/tools/unknown_tool", "/tools/a/b"])
def test_c05_unknown_or_nested_tool_name(client: TestClient, path: str) -> None:
    """Unknown or path-like tool names return not_found envelope."""
    resp = client.post(
        path,
        json={"caller_id": "P001", "role": "parent", "args": {}},
    )
    assert resp.status_code == 404
    _assert_error_envelope(resp, "not_found")


def test_c06_malformed_json_and_invalid_encoding(client: TestClient) -> None:
    """Malformed JSON or bad UTF-8 returns safe invalid_request without 422 traceback."""
    resp = client.post(
        "/tools/list_students",
        content=b"{bad-json",
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 400
    body = _assert_error_envelope(resp, "invalid_request")
    assert "bad-json" not in body["error"]["message"]

    resp_bytes = client.post(
        "/tools/list_students",
        content=b"\xff\xfe",
        headers={"Content-Type": "application/json"},
    )
    assert resp_bytes.status_code == 400
    _assert_error_envelope(resp_bytes, "invalid_request")


def test_c07_unexpected_server_error_returns_safe_500(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """Unexpected server error returns generic HTTP 500 envelope without leaking details."""
    test_app = create_app(data_dir=DEFAULT_DATA_DIR, log_path=tmp_path / "actions_log.jsonl")
    test_client = TestClient(test_app, raise_server_exceptions=False)

    def _boom(*args, **kwargs):
        raise RuntimeError("secret-db-path-/etc/passwd")

    monkeypatch.setattr("app.main.authenticate_caller", _boom)
    resp = test_client.post(
        "/tools/list_students",
        json={"caller_id": "P001", "role": "parent", "args": {}},
    )
    assert resp.status_code == 500
    body = _assert_error_envelope(resp, "invalid_request")
    assert "secret-db-path" not in body["error"]["message"]


def test_c08_catalog_schema_matches_models(client: TestClient) -> None:
    """GET /tools and OpenAPI schemas match actual validation and response contracts."""
    catalog = {item["name"]: item for item in client.get("/tools").json()}

    prog_schema = catalog["get_progress"]["parameters"]
    assert "from" in prog_schema["properties"]
    assert "from_date" not in prog_schema["properties"]
    assert prog_schema["required"] == ["student_id"]

    sess_schema = catalog["list_sessions"]["parameters"]
    assert sess_schema["required"] == ["student_id"]
    assert "status" in sess_schema["properties"]

    resched_schema = catalog["reschedule_session"]["parameters"]
    assert set(resched_schema["required"]) == {"session_id", "new_datetime"}

    openapi = client.get("/openapi.json").json()
    post_op = openapi["paths"]["/tools/{tool_name}"]["post"]
    post_schema = post_op["requestBody"]["content"]["application/json"]["schema"]
    assert post_schema.get("$ref") == "#/components/schemas/ToolRequest"

    # 422 and FastAPI default validation schemas must not be advertised
    assert "422" not in post_op["responses"]
    comp_schemas = openapi["components"]["schemas"]
    assert "HTTPValidationError" not in comp_schemas
    assert "ValidationError" not in comp_schemas

    # Documented responses match actual behavior on all three endpoints
    assert set(post_op["responses"].keys()) == {"200", "400", "404", "500"}
    r200 = post_op["responses"]["200"]["content"]["application/json"]["schema"]["anyOf"]
    assert [item["$ref"] for item in r200] == [
        "#/components/schemas/ToolSuccessResponse",
        "#/components/schemas/ToolErrorResponse",
    ]
    for code in ("400", "404", "500"):
        assert (
            post_op["responses"][code]["content"]["application/json"]["schema"]["$ref"]
            == "#/components/schemas/ToolErrorResponse"
        )

    reset_op = openapi["paths"]["/reset"]["post"]
    assert set(reset_op["responses"].keys()) == {"200", "500"}
    assert (
        reset_op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        == "#/components/schemas/ToolSuccessResponse"
    )

    tools_op = openapi["paths"]["/tools"]["get"]
    assert set(tools_op["responses"].keys()) == {"200", "500"}
    assert (
        tools_op["responses"]["200"]["content"]["application/json"]["schema"]["items"]["$ref"]
        == "#/components/schemas/ToolCatalogItem"
    )

    assert set(comp_schemas["ToolSuccessResponse"]["required"]) == {"ok", "data"}
    assert set(comp_schemas["ToolErrorResponse"]["required"]) == {"ok", "error"}
