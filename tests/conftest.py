"""Shared pytest fixtures for isolated store and app instances."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.store import DEFAULT_DATA_DIR, Store


@pytest.fixture()
def store(tmp_path: Path) -> Store:
    """Return a fresh Store backed by original data and a temp action log."""
    return Store(data_dir=DEFAULT_DATA_DIR, log_path=tmp_path / "actions_log.jsonl")


@pytest.fixture()
def app(tmp_path: Path):
    """Return a fresh FastAPI app with an isolated temporary action log."""
    return create_app(data_dir=DEFAULT_DATA_DIR, log_path=tmp_path / "actions_log.jsonl")


@pytest.fixture()
def client(app) -> TestClient:
    """Return a synchronous TestClient bound to the isolated app."""
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def copied_data_dir(tmp_path: Path) -> Path:
    """Copy original JSON files to a temporary directory for synthetic fault tests."""
    dest = tmp_path / "data"
    shutil.copytree(DEFAULT_DATA_DIR, dest)
    return dest
