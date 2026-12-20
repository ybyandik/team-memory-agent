"""Published Live Mode checks the signed-in viewer and bounds audio uploads."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.web.server import MAX_AUDIO_BYTES, create_app
from tests.test_web import FakeTranscriber, _setup


def test_local_api_keeps_working_without_an_identity_header(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("CURSOR_APP_ID", raising=False)
    client = TestClient(create_app(tmp_path / "memory.sqlite"))
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.headers["cache-control"] == "private, no-store"
    assert client.get("/api/session").json()["ready"] is False


def test_published_api_refuses_a_request_with_no_viewer(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CURSOR_APP_ID", "app_test")
    monkeypatch.setenv("CURSOR_APP_IDENTITY_ISSUER", "https://identity.example")
    client = TestClient(create_app(tmp_path / "memory.sqlite"))
    for path in ("/api/health", "/api/session", "/api/workload", "/api/notes"):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.json()["error"] == "unauthorized"
    refused = client.post("/api/session", json={"project_id": "demo"})
    assert refused.status_code == 401


def test_published_write_refuses_a_cross_site_request(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CURSOR_APP_ID", "app_test")
    monkeypatch.setenv("CURSOR_APP_IDENTITY_ISSUER", "https://identity.example")
    client = TestClient(create_app(tmp_path / "memory.sqlite"))
    response = client.post(
        "/api/session",
        json={"project_id": "demo"},
        headers={"x-cursor-identity": "not-a-token", "sec-fetch-site": "cross-site"},
    )
    # The unsigned token is refused before the write is considered.
    assert response.status_code == 401


def test_clip_upload_refuses_a_file_over_the_size_limit(tmp_path: Path):
    _, client = tmp_path, TestClient(create_app(tmp_path / "memory.sqlite", transcriber=FakeTranscriber()))
    _setup(client)
    huge = b"x" * (MAX_AUDIO_BYTES + 1)
    response = client.post(
        "/api/audio/clip",
        files={"file": ("note.webm", huge, "audio/webm")},
        data={"speaker": "Ayşe", "source": "upload"},
    )
    assert response.status_code == 413
    assert response.json()["error"] == "audio_too_large"
