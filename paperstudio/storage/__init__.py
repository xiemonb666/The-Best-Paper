"""Local project persistence with content-addressed originals and durable undo/redo."""

from .store import ProjectStore, VersionConflict

__all__ = ["ProjectStore", "VersionConflict"]
