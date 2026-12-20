"""Hosted Live Mode seed: empty databases get the three-meeting demo with B1."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.web.demo_seed import seed_demo_if_empty
from app.web.identity import use_test_viewer
from app.web.server import create_app, hosted_app, main


def test_empty_database_seeds_three_meetings_and_outputs(tmp_path: Path):
    db = tmp_path / "memory.sqlite"
    assert seed_demo_if_empty(db) is True
    assert seed_demo_if_empty(db) is False

    app = create_app(db)
    use_test_viewer(app)
    client = TestClient(app)
    session = client.get("/api/session").json()
    assert session["ready"] is True
    assert session["project_id"] == "demo"
    assert session["coordinator"] == "Zeynep"
    assert [meeting["meeting_no"] for meeting in session["meetings"] if meeting["locked"]] == [1, 2, 3]
    assert session["tasks"]

    load = client.get("/api/workload")
    assert load.status_code == 200, load.text
    people = {person["name"]: person for person in load.json()["people"]}
    assert set(people) >= {"Ali", "Ayşe", "Can", "Zeynep"}
    assert sum(person["open"] + person["done"] for person in people.values()) >= 1

    owner = client.get("/api/owner", params={"q": "login page"})
    assert owner.status_code == 200, owner.text
    assert owner.json()["kind"] == "task"

    notes = client.get("/api/notes", params={"meeting": 1})
    assert notes.status_code == 200, notes.text
    assert notes.json()["meeting_no"] == 1
    assert notes.json()["markdown"]

    later = client.get("/api/notes", params={"meeting": 3})
    assert later.status_code == 200, later.text
    assert later.json()["meeting_no"] == 3


def test_hosted_app_seeds_and_serves_the_gui(tmp_path: Path, monkeypatch):
    db = tmp_path / "hosted.sqlite"
    monkeypatch.setenv("LIVE_DB", str(db))
    hosted = hosted_app()
    use_test_viewer(hosted)
    client = TestClient(hosted)
    page = client.get("/")
    assert page.status_code == 200
    assert "Live Mode" in page.text
    assert "window.LIVE_BASE" in page.text
    session = client.get("/api/session").json()
    assert session["ready"] is True
    assert client.get("/api/workload").status_code == 200
    assert client.get("/api/notes").status_code == 200


def test_index_injects_the_host_base_path(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BASE_PATH", "/apps/team-memory")
    app = create_app(tmp_path / "memory.sqlite")
    use_test_viewer(app)
    client = TestClient(app)
    page = client.get("/").text
    assert 'window.LIVE_BASE="/apps/team-memory"' in page
    assert '<base href="/apps/team-memory/">' in page


def test_cli_defaults_do_not_require_db(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.delenv("HOST", raising=False)
    try:
        main(["--help"])
    except SystemExit as exc:
        assert exc.code == 0
