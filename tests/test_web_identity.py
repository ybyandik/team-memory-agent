"""Live Mode API authentication, host bind default, and audio upload bounds."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.web.identity import bind_host, use_test_viewer
from app.web.server import MAX_AUDIO_BYTES, create_app, main
from tests.test_web import FakeTranscriber, _setup


def _authed(app):
    use_test_viewer(app)
    return TestClient(app)


def test_api_routes_require_a_viewer_when_published(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CURSOR_APP_ID", "app_test")
    monkeypatch.setenv("CURSOR_APP_IDENTITY_ISSUER", "https://identity.example")
    app = create_app(tmp_path / "memory.sqlite")
    use_test_viewer(app)  # production ignores the override
    client = TestClient(app)
    for path in ("/api/health", "/api/session", "/api/workload", "/api/notes", "/api/tasks"):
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
    assert response.status_code == 401


def test_local_gui_api_accepts_the_simulated_viewer(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("CURSOR_APP_ID", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    client = TestClient(create_app(tmp_path / "memory.sqlite"))
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.headers["cache-control"] == "private, no-store"
    assert client.get("/api/session").json()["ready"] is False


def test_tests_can_attach_a_viewer_override(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("CURSOR_APP_ID", raising=False)
    client = _authed(create_app(tmp_path / "memory.sqlite"))
    assert client.get("/api/session").status_code == 200


def test_clip_upload_refuses_a_file_over_the_size_limit(tmp_path: Path):
    client = _authed(create_app(tmp_path / "memory.sqlite", transcriber=FakeTranscriber()))
    _setup(client)
    huge = b"x" * (MAX_AUDIO_BYTES + 1)
    response = client.post(
        "/api/audio/clip",
        files={"file": ("note.webm", huge, "audio/webm")},
        data={"speaker": "Ayşe", "source": "upload"},
    )
    assert response.status_code == 413
    assert response.json()["error"] == "audio_too_large"


def test_local_launcher_defaults_to_loopback(monkeypatch):
    monkeypatch.delenv("HOST", raising=False)
    monkeypatch.delenv("CURSOR_APP_ID", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    assert bind_host() == "127.0.0.1"
    monkeypatch.setenv("HOST", "0.0.0.0")
    assert bind_host() == "0.0.0.0"
    monkeypatch.delenv("HOST", raising=False)
    monkeypatch.setenv("CURSOR_APP_ID", "app_test")
    assert bind_host() == "0.0.0.0"


def test_cli_help_still_exits_cleanly():
    try:
        main(["--help"])
    except SystemExit as exc:
        assert exc.code == 0
