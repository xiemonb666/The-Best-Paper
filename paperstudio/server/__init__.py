"""Local FastAPI server powering Paper Studio Web UI and API."""

from .app import create_app

__all__ = ["create_app"]
