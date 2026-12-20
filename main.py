"""Hosted Live Mode entry point.

Grok Build / Toft looks for a root `main.py` and a FastAPI object named `app`.
The GUI and API live in `app.web.server`. An empty database is seeded with the
three-meeting demo so the Team outputs panel is populated on first open.
"""

from app.web.server import hosted_app

app = hosted_app()


def create_app():
    """Factory for hosts that look for a no-argument `create_app()`."""
    return hosted_app()
