"""Seed Live Mode with the three-meeting demo when the database is empty.

The preview host starts with an empty SQLite file. This loads `samples/demo`,
runs baseline B1 (no model), and approves every valid proposal so the Team
outputs panel has a workload table, owners, and draft notes as soon as the
page opens.
"""

from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

from app.transcript import find_agent_inputs, load_meeting
from app.web.review_api import decide, list_proposals
from app.web.runner import RunManager
from app.web.session import LiveSession

ROOT = Path(__file__).resolve().parents[2]
DEMO_PROJECT = ROOT / "samples" / "demo"
RUN_TIMEOUT_S = 30.0


def default_db_path() -> Path:
    """Project database used when the host starts the server with no --db flag."""
    return ROOT / "data" / "live" / "memory.sqlite"


def seed_demo_if_empty(db: str | Path, *, project: Path | None = None) -> bool:
    """Fill an empty Live Mode database with the demo team and approved tasks.

    Returns True when this call wrote the seed. A database that already has a
    team is left unchanged.
    """
    db = Path(db)
    session = LiveSession(db)
    if session.public()["ready"]:
        return False
    seed_demo(session, project=project)
    return True


def seed_demo(session: LiveSession, *, project: Path | None = None) -> None:
    """Run the three demo meetings with B1 and approve every valid proposal."""
    inputs = find_agent_inputs(project or DEMO_PROJECT)
    dates = json.loads((inputs / "meetings.json").read_text(encoding="utf-8"))["meeting_dates"]
    first, team = load_meeting(inputs, 1)
    session.setup(
        project_id=team.project_id,
        coordinator=team.coordinator,
        members=[member.model_dump(mode="json") for member in team.members],
        meeting_date=first.meeting_date,
    )
    runs = RunManager(session)
    for meeting_no, day in enumerate(dates, start=1):
        if meeting_no > 1:
            session.next_meeting(date.fromisoformat(day))
        meeting, _team = load_meeting(inputs, meeting_no)
        for utterance in meeting.utterances:
            session.add_line(utterance.speaker, utterance.text)
        started = runs.start("b1")
        _wait_for_run(runs, started["run_id"])
        for proposal in list_proposals(session)["proposals"]:
            if proposal["decision"] is not None:
                continue
            if proposal["validation"]["status"] != "valid":
                continue
            decide(session, proposal["proposal_id"], "approve")


def _wait_for_run(runs: RunManager, run_id: str) -> None:
    deadline = time.monotonic() + RUN_TIMEOUT_S
    last: dict = {}
    while time.monotonic() < deadline:
        last = runs.view(run_id)
        if last["status"] in {"completed", "failed"}:
            if last["status"] != "completed":
                raise RuntimeError(f"Demo seed run {run_id} failed: {last.get('error')}")
            return
        time.sleep(0.02)
    raise TimeoutError(f"Demo seed run {run_id} did not finish: {last}")
