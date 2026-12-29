"""One SQLite database per project. Only the active timeline can be truncated."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Iterator
from uuid import uuid4

from paperstudio.models import DecisionEvent, ProjectState, SourceFile

from ._sqlite import configure_checkpoints


class VersionConflict(ValueError):
    """The caller based an edit on a different version of this project."""

    def __init__(self, expected: int, actual: int):
        self.expected = expected
        self.actual = actual
        super().__init__(f"Project version conflict: expected {expected}, found {actual}")


_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS source_files (
    position INTEGER PRIMARY KEY,
    file_id TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL,
    metadata TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS source_by_hash ON source_files(sha256);
CREATE TABLE IF NOT EXISTS revisions (
    id TEXT PRIMARY KEY,
    state_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS timeline (
    depth INTEGER PRIMARY KEY CHECK (depth >= 0),
    revision_id TEXT NOT NULL UNIQUE REFERENCES revisions(id)
);
CREATE TABLE IF NOT EXISTS project (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    id TEXT NOT NULL UNIQUE,
    version INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    depth INTEGER NOT NULL REFERENCES timeline(depth)
);
CREATE TABLE IF NOT EXISTS decision_events (
    version INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    project_id TEXT NOT NULL REFERENCES project(id),
    action TEXT NOT NULL,
    proposal_id TEXT,
    before_revision_id TEXT NOT NULL REFERENCES revisions(id),
    after_revision_id TEXT NOT NULL REFERENCES revisions(id),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_by_proposal ON decision_events(proposal_id, version);
CREATE TRIGGER IF NOT EXISTS no_event_replace BEFORE INSERT ON decision_events
WHEN EXISTS (SELECT 1 FROM decision_events WHERE id = NEW.id OR version = NEW.version)
BEGIN SELECT RAISE(ABORT, 'Decision history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_event_update BEFORE UPDATE ON decision_events
BEGIN SELECT RAISE(ABORT, 'Decision history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_event_delete BEFORE DELETE ON decision_events
BEGIN SELECT RAISE(ABORT, 'Decision history is append-only'); END;
"""


class ProjectStore:
    def __init__(self, project_dir: str | Path):
        self.project_dir = Path(project_dir).resolve()
        self.db_path = self.project_dir / "project.sqlite3"
        self.objects = self.project_dir / "objects" / "sha256"

    @contextmanager
    def _transaction(self, *, create: bool = False, write: bool = False) -> Iterator[sqlite3.Connection]:
        if create:
            self.project_dir.mkdir(parents=True, exist_ok=True)
        elif not self.db_path.is_file():
            raise FileNotFoundError(self.db_path)
        uri = self.db_path.as_uri() + ("?mode=rwc" if create else "?mode=rw")
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None, timeout=15)) as db, db:
            db.row_factory = sqlite3.Row
            configure_checkpoints(db)
            db.execute("PRAGMA foreign_keys = ON")
            if create:
                if db.execute("PRAGMA journal_mode = WAL").fetchone()[0] != "wal":
                    raise RuntimeError("Could not enable SQLite WAL mode")
                db.executescript(_SCHEMA)
            else:
                # Acquire the writer lock before observing and checking the version.
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def _object_path(self, digest: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("Invalid SHA-256 digest")
        path = self.objects / digest
        if path.resolve() != path or path.is_symlink():
            raise ValueError("Object path must be inside the project without symlinks")
        return path

    def read_object(self, sha256: str) -> bytes:
        data = self._object_path(sha256).read_bytes()
        if hashlib.sha256(data).hexdigest() != sha256:
            raise ValueError(f"Corrupt source object: SHA-256 mismatch for {sha256}")
        return data

    def _put_object(self, digest: str, data: bytes) -> None:
        path = self._object_path(digest)
        if path.exists():
            self.read_object(digest)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        # Publish complete files before committing the manifest. A failed creation
        # can leave a valid unreferenced object, safe to reuse on the next try.
        stream = NamedTemporaryFile(dir=path.parent, delete=False)
        try:
            with stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                # Windows rename fails on an existing target, even on volumes
                # without hard links. POSIX rename would overwrite that target.
                if os.name == "nt":
                    os.rename(stream.name, path)
                else:
                    os.link(stream.name, path)
            except FileExistsError:
                self.read_object(digest)
        finally:
            Path(stream.name).unlink(missing_ok=True)

    @staticmethod
    def _validate_objects(state: ProjectState, objects: dict[str, bytes]) -> None:
        ids = {source.id for source in state.files}
        if len(ids) != len(state.files) or ids != objects.keys():
            raise ValueError("Source file IDs and supplied objects do not match")
        for source in state.files:
            data = objects[source.id]
            if not isinstance(data, bytes):
                raise ValueError(f"Expected source bytes: {source.path}")
            if len(data) != source.size_bytes or hashlib.sha256(data).hexdigest() != source.sha256:
                raise ValueError(f"Source size or SHA-256 mismatch: {source.path}")

    def create(self, state: ProjectState, objects: dict[str, bytes]) -> ProjectState:
        self._validate_objects(state, objects)
        with self._transaction(create=True) as db:
            if db.execute("SELECT 1 FROM project").fetchone():
                raise FileExistsError(f"Project already exists: {self.project_dir}")
            for position, source in enumerate(state.files):
                self._put_object(source.sha256, objects[source.id])
                db.execute(
                    "INSERT INTO source_files VALUES (?, ?, ?, ?)",
                    (position, source.id, source.sha256, source.model_dump_json()),
                )
            self._append_revision(db, state, 0)
            project = state.project
            db.execute(
                "INSERT INTO project VALUES (1, ?, ?, ?, 0)",
                (project.id, project.version, project.updated_at.isoformat()),
            )
            return self._load(db)

    @staticmethod
    def _append_revision(db: sqlite3.Connection, state: ProjectState, depth: int) -> None:
        revision_id = str(uuid4())
        # The initial manifest remains in source_files. Keep later manifests
        # alongside their nodes so undo/redo needs no migration or file writes.
        exclude = {"can_undo", "can_redo"}
        if depth == 0:
            exclude.add("files")
        payload = state.model_dump_json(exclude=exclude)
        db.execute("INSERT INTO revisions VALUES (?, ?)", (revision_id, payload))
        db.execute("INSERT INTO timeline VALUES (?, ?)", (depth, revision_id))

    @staticmethod
    def _sources(db: sqlite3.Connection) -> list[SourceFile]:
        rows = db.execute("SELECT metadata FROM source_files ORDER BY position")
        return [SourceFile.model_validate_json(row[0]) for row in rows]

    def _load(self, db: sqlite3.Connection) -> ProjectState:
        row = db.execute(
            """SELECT p.*, r.state_json, EXISTS(
                   SELECT 1 FROM timeline WHERE depth > p.depth
               ) AS can_redo
               FROM project p JOIN timeline t ON t.depth = p.depth
               JOIN revisions r ON r.id = t.revision_id"""
        ).fetchone()
        if row is None:
            raise FileNotFoundError(f"No project in {self.project_dir}")
        state = ProjectState.model_validate_json(row["state_json"])
        if "files" not in state.model_fields_set:  # Initial and all pre-v7 revisions.
            state.files = self._sources(db)
        state.project.project_dir = str(self.project_dir)
        state.project.version = row["version"]
        state.project.updated_at = datetime.fromisoformat(row["updated_at"])
        state.can_undo = row["depth"] > 0
        state.can_redo = bool(row["can_redo"])
        return state

    def load(self) -> ProjectState:
        with self._transaction() as db:
            return self._load(db)

    def save(
        self, state: ProjectState, *, action: str, expected_version: int, proposal_id: str | None = None
    ) -> ProjectState:
        return self._change(action, expected_version, state, proposal_id)

    def sync_sources(
        self, state: ProjectState, objects: dict[str, bytes], *, expected_version: int
    ) -> ProjectState:
        """Commit a re-ingested manuscript and its complete file-ID-to-bytes mapping."""
        if not isinstance(objects, dict):
            raise ValueError("Expected a complete mapping of source file IDs to bytes")
        return self._change("sync_external_source", expected_version, state, objects=objects.copy())

    def undo(self, *, expected_version: int) -> ProjectState:
        return self._change("undo", expected_version)

    def redo(self, *, expected_version: int) -> ProjectState:
        return self._change("redo", expected_version)

    def _change(
        self,
        action: str,
        expected_version: int,
        state: ProjectState | None = None,
        proposal_id: str | None = None,
        *,
        objects: dict[str, bytes] | None = None,
    ) -> ProjectState:
        with self._transaction(write=True) as db:
            head = db.execute(
                "SELECT p.*, t.revision_id FROM project p JOIN timeline t USING(depth)"
            ).fetchone()
            if head is None:
                raise FileNotFoundError(f"No project in {self.project_dir}")
            if expected_version != head["version"]:
                raise VersionConflict(expected_version, head["version"])
            depth = head["depth"]
            version = expected_version + 1
            now = datetime.now(timezone.utc)
            if state is not None:
                if state.project.id != head["id"]:
                    raise ValueError("Project identity is immutable")
                if state.project.version != expected_version:
                    raise VersionConflict(state.project.version, head["version"])
                if objects is None:
                    if state.files != self._load(db).files:
                        raise ValueError("Source manifest is immutable during ordinary saves")
                else:
                    paths = {source.path for source in state.files}
                    if not paths or len(paths) != len(state.files):
                        raise ValueError("Expected a nonempty source manifest with unique paths")
                    self._validate_objects(state, objects)
                    for source in state.files:
                        self._put_object(source.sha256, objects[source.id])
                db.execute("DELETE FROM timeline WHERE depth > ?", (depth,))
                depth += 1
                project = state.project.model_copy(update={"version": version, "updated_at": now})
                self._append_revision(db, state.model_copy(update={"project": project}), depth)
            else:
                depth += -1 if action == "undo" else 1
            target = db.execute("SELECT revision_id FROM timeline WHERE depth = ?", (depth,)).fetchone()
            if target is None:
                return self._load(db)

            event = DecisionEvent(
                project_id=head["id"],
                action=action,
                proposal_id=proposal_id,
                version=version,
                before_revision_id=head["revision_id"],
                after_revision_id=target[0],
                created_at=now,
            )
            db.execute(
                "UPDATE project SET depth = ?, version = ?, updated_at = ? WHERE singleton = 1",
                (depth, version, now.isoformat()),
            )
            db.execute(
                """INSERT INTO decision_events
                   (version, id, project_id, action, proposal_id, before_revision_id, after_revision_id, created_at)
                   VALUES (:version, :id, :project_id, :action, :proposal_id, :before_revision_id,
                           :after_revision_id, :created_at)""",
                event.model_dump(mode="json"),
            )
            return self._load(db)

    def history(self) -> list[DecisionEvent]:
        with self._transaction() as db:
            rows = db.execute("SELECT * FROM decision_events ORDER BY version")
            return [DecisionEvent.model_validate(dict(row)) for row in rows]
