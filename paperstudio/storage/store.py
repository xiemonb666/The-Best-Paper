"""One SQLite database per project. Only the active timeline can be truncated."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import sqlite3
from contextlib import ExitStack, closing, contextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from threading import local
from typing import Callable, Iterator, Literal, TypeVar
from uuid import uuid4

from pydantic import BaseModel, Field

from paperstudio.models import DecisionEvent, ProjectState, SourceFile
from paperstudio.patch.export import _check_links

from . import _candidate_trees, _publication
from ._sqlite import BUSY_TIMEOUT_MS, configure_checkpoints, enable_wal, read_snapshot


_SCHEMA_VERSION = 15
_Result = TypeVar("_Result")


class _Transactions(local):
    """Synchronous units of work shared by handles to the same resolved path."""

    def __init__(self) -> None:
        self.active: dict[Path, sqlite3.Connection] = {}
        self.publications: dict[Path, list[Path]] = {}


_transactions = _Transactions()


class _Manifest(BaseModel):
    """Read only source metadata, skipping nodes and proposals in the revision."""

    files: list[SourceFile] = Field(default_factory=list)


_LINK_UNAVAILABLE = {
    errno.EACCES, errno.EPERM, errno.EXDEV, errno.ENOSYS, errno.ENOTSUP, errno.EMLINK,
    errno.EINVAL, errno.EOPNOTSUPP,
}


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


_EVENT_COLUMNS = {
    "rationale": "TEXT NOT NULL DEFAULT ''",
    "actor": "TEXT NOT NULL DEFAULT 'author'",
    "candidate_hash": "TEXT NOT NULL DEFAULT ''",
    "proposal_ids": "TEXT NOT NULL DEFAULT '[]'",
}
_TRANSIENT_FIELDS = {"can_undo", "can_redo", "project_revision_id", "evidence_pointers"}


def _migrate(db: sqlite3.Connection) -> None:
    """Run under the writer lock. Old databases remain readable before the first write."""
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > _SCHEMA_VERSION:
        raise ValueError(f"Unsupported project schema version {version}")
    columns = {row["name"] for row in db.execute("PRAGMA table_info(decision_events)")}
    for name, definition in _EVENT_COLUMNS.items():
        if name not in columns:
            db.execute(f"ALTER TABLE decision_events ADD COLUMN {name} {definition}")
    db.execute("""CREATE TABLE IF NOT EXISTS revision_evidence (
        revision_id TEXT NOT NULL REFERENCES revisions(id),
        artifact_path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        PRIMARY KEY (revision_id, artifact_path)
    )""")
    # v13 and v14 used the same, unversioned schema. Model additions are
    # defaulted at read time, preserving original revision JSON and IDs.
    if version < _SCHEMA_VERSION:
        db.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")


def _validate_pointer(path: str, digest: str) -> None:
    key = PurePosixPath(path)
    if (not key.parts or key.is_absolute() or ".." in key.parts or key.as_posix() != path
            or "\\" in path or ":" in path or "\x00" in path):
        raise ValueError("Expected a relative evidence artifact path")
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("Invalid evidence SHA-256 digest")


class ProjectStore:
    def __init__(self, project_dir: str | Path):
        requested = Path(project_dir)
        self.project_dir = requested.resolve()
        if (os.name == "nt" and self.project_dir.drive.startswith("\\\\?\\")
                and not requested.drive.startswith("\\\\?\\")):
            # A concurrent mkdir can change ERROR_PATH_NOT_FOUND to
            # ERROR_FILE_NOT_FOUND during realpath's prefix check. Resolve the
            # original spelling again so SQLite never sees a transient %3F host.
            self.project_dir = requested.resolve()
        self.db_path = self.project_dir / "project.sqlite3"
        self.objects = self.project_dir / "objects" / "sha256"
        # Only independently re-rendered legacy pages enter this process-local cache.
        self._render_hashes: dict[tuple, str] = {}

    @contextmanager
    def _transaction(self, *, create: bool = False, write: bool = False) -> Iterator[sqlite3.Connection]:
        active = _transactions.active.get(self.db_path)
        if active is not None:
            if create:
                raise FileExistsError(f"Project already exists: {self.project_dir}")
            if not active.in_transaction:
                raise RuntimeError("Project transaction has been rolled back")
            # Rolling back a failed inner call must leave the outer transaction
            # usable even when its caller catches the exception and continues.
            if write:
                active.execute("SAVEPOINT project_change")
            jobs = _transactions.publications[self.db_path]
            checkpoint = len(jobs)
            try:
                yield active
            except BaseException:
                if write and active.in_transaction:
                    active.execute("ROLLBACK TO project_change")
                    if len(jobs) > checkpoint:
                        try:
                            _publication.compensate(self.project_dir, jobs[checkpoint:])
                        except BaseException:
                            # The outer caller might catch this exception. It must
                            # not commit or discard an incomplete recovery record.
                            active.rollback()
                            raise
                        del jobs[checkpoint:]
                raise
            finally:
                if write and active.in_transaction:
                    active.execute("RELEASE project_change")
            return
        if create:
            self.project_dir.mkdir(parents=True, exist_ok=True)
        elif not self.db_path.is_file():
            raise FileNotFoundError(self.db_path)
        uri = self.db_path.as_uri() + ("?mode=rwc" if create else "?mode=rw")
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None, timeout=BUSY_TIMEOUT_MS / 1000)) as db, db:
            db.row_factory = sqlite3.Row
            configure_checkpoints(db)
            db.execute("PRAGMA foreign_keys = ON")
            if create or write:
                enable_wal(db)
            recovery = bool(_publication.pending(self.project_dir))
            if create:
                db.executescript(_SCHEMA)
            else:
                # Acquire the writer lock before observing and checking the version.
                db.execute("BEGIN IMMEDIATE" if write or recovery else "BEGIN")
            if write or recovery:
                _publication.recover(self.project_dir, db)
            if create or write:
                _migrate(db)
                retry_mirrors = _candidate_trees.install(db, self) or _candidate_trees.pending(db)
            if not (create or write):
                yield db
                return
            jobs = []
            _transactions.active[self.db_path] = db
            _transactions.publications[self.db_path] = jobs
            try:
                yield db
                if not db.in_transaction:
                    raise RuntimeError("Project transaction has been rolled back")
                refresh_trees = retry_mirrors or _candidate_trees.prepare(self.project_dir, db)
                db.commit()
            except BaseException:
                if jobs:
                    if db.in_transaction:
                        _publication.compensate(self.project_dir, jobs)
                    else:
                        # A failed COMMIT can already have ended the transaction.
                        # Reacquire the writer lock and consult its durable result.
                        db.execute("BEGIN IMMEDIATE")
                        _publication.recover(self.project_dir, db)
                raise
            finally:
                del _transactions.active[self.db_path]
                del _transactions.publications[self.db_path]
            for directory in jobs:
                _publication.cleanup(directory)
            if refresh_trees:
                _candidate_trees.refresh(self.project_dir, db)

    def _publication_stage(self) -> Path:
        db = _transactions.active.get(self.db_path)
        if db is None or not db.in_transaction:
            raise RuntimeError("Artifact publication requires an active project writer")
        return _publication.stage(self.project_dir, db, _transactions.publications[self.db_path])

    @contextmanager
    def atomic(self) -> Iterator[ProjectState]:
        """Read the current head under the SQLite writer lock for a short edit.

        Call save/undo/redo explicitly. Synchronous calls on this thread to
        the same project share one commit, including calls via other handles.
        Exceptions roll back all database changes and registered artifact
        publications. Other filesystem and provider operations are independent.
        """
        with self._transaction(write=True) as db:
            yield self._load(db)
            if not db.in_transaction:
                raise RuntimeError("Project transaction has been rolled back")

    def _object_path(self, digest: str, *, create_parent: bool = False) -> Path:
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("Invalid SHA-256 digest")
        if create_parent and not self.objects.is_dir():
            # On Windows, resolving a missing file while another creator makes
            # its parents can return a transient extended-length path. Check for
            # links before mkdir so even a missing child cannot be created outside.
            _check_links(self.objects)
            self.objects.mkdir(parents=True, exist_ok=True)
        path = self.objects / digest
        if path.resolve() != path or path.is_symlink():
            raise ValueError("Object path must be inside the project without symlinks")
        return path

    def read_object(self, sha256: str) -> bytes:
        data = self._object_path(sha256).read_bytes()
        if hashlib.sha256(data).hexdigest() != sha256:
            raise ValueError(f"Corrupt source object: SHA-256 mismatch for {sha256}")
        return data

    @contextmanager
    def _stage_object(self, digest: str, data: bytes) -> Iterator[Path | None]:
        path = self._object_path(digest, create_parent=True)
        if path.exists():
            self.read_object(digest)
            yield None
            return
        # Keep a private, durable copy on the target filesystem. No writer lock
        # is needed for copying, verifying existing bytes, or syncing the file.
        stream = NamedTemporaryFile(dir=path.parent, delete=False)
        try:
            with stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            yield Path(stream.name)
        finally:
            with suppress(OSError):
                Path(stream.name).unlink(missing_ok=True)

    def _publish_object(self, digest: str, staged: Path) -> None:
        path = self._object_path(digest)
        try:
            try:
                os.link(staged, path)
                return
            except (AttributeError, NotImplementedError):
                pass
            except OSError as exc:
                if exc.errno not in _LINK_UNAVAILABLE:
                    raise
            # Filesystems without hard links can use the staged copy directly.
            # A same-directory rename keeps partially written bytes invisible.
            if path.exists():
                self.read_object(digest)
                return
            os.rename(staged, path)
        except FileExistsError:
            self.read_object(digest)

    def _put_object(self, digest: str, data: bytes) -> None:
        """Publish a standalone object (e.g. a rendered PDF)."""
        with self._stage_object(digest, data) as staged:
            if staged is not None:
                self._publish_object(digest, staged)

    @contextmanager
    def _stage_objects(
        self, state: ProjectState | None, objects: dict[str, bytes] | None
    ) -> Iterator[dict[str, Path]]:
        staged: dict[str, Path] = {}
        with ExitStack() as stack:
            if state is not None and objects is not None:
                self._validate_objects(state, objects)
                unique = {source.sha256: objects[source.id] for source in state.files}
                for digest, data in unique.items():
                    path = stack.enter_context(self._stage_object(digest, data))
                    if path is not None:
                        staged[digest] = path
            yield staged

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
        if not isinstance(objects, dict):
            raise ValueError("Expected a complete mapping of source file IDs to bytes")
        with self._stage_objects(state, objects) as staged, self._transaction(create=True) as db:
            if db.execute("SELECT 1 FROM project").fetchone():
                raise FileExistsError(f"Project already exists: {self.project_dir}")
            for digest, path in staged.items():
                self._publish_object(digest, path)
            for position, source in enumerate(state.files):
                db.execute(
                    "INSERT INTO source_files VALUES (?, ?, ?, ?)",
                    (position, source.id, source.sha256, source.model_dump_json()),
                )
            # Initial and pre-v7 revisions keep source metadata in source_files.
            payload = state.model_dump_json(exclude=_TRANSIENT_FIELDS | {"files"})
            self._append_revision(db, payload, 0)
            project = state.project
            db.execute(
                "INSERT INTO project VALUES (1, ?, ?, ?, 0)",
                (project.id, project.version, project.updated_at.isoformat()),
            )
            return self._load(db)

    @staticmethod
    def _append_revision(db: sqlite3.Connection, payload: str, depth: int) -> None:
        revision_id = str(uuid4())
        db.execute("INSERT INTO revisions VALUES (?, ?)", (revision_id, payload))
        db.execute("INSERT INTO timeline VALUES (?, ?)", (depth, revision_id))

    @staticmethod
    def _sources(db: sqlite3.Connection) -> list[SourceFile]:
        rows = db.execute("SELECT metadata FROM source_files ORDER BY position")
        return [SourceFile.model_validate_json(row[0]) for row in rows]

    def _revision_files(self, db: sqlite3.Connection, revision_id: str) -> list[SourceFile]:
        row = db.execute("SELECT state_json FROM revisions WHERE id = ?", (revision_id,)).fetchone()
        manifest = _Manifest.model_validate_json(row[0])
        return manifest.files if "files" in manifest.model_fields_set else self._sources(db)

    def _load(self, db: sqlite3.Connection, *, depth: int | None = None) -> ProjectState:
        row = db.execute(
            """SELECT p.id, p.version, p.updated_at, t.depth, t.revision_id, r.state_json, EXISTS(
                   SELECT 1 FROM timeline WHERE depth > t.depth
               ) AS can_redo
               FROM project p JOIN timeline t ON t.depth = COALESCE(?, p.depth)
               JOIN revisions r ON r.id = t.revision_id""",
            (depth,),
        ).fetchone()
        if row is None:
            raise FileNotFoundError(f"No project in {self.project_dir}")
        state = ProjectState.model_validate_json(row["state_json"])
        if state.project.id != row["id"]:
            raise ValueError("Revision belongs to a different project")
        if "files" not in state.model_fields_set:  # Initial and all pre-v7 revisions.
            state.files = self._sources(db)
        state.project.project_dir = str(self.project_dir)
        state.project.version = row["version"]
        state.project.updated_at = datetime.fromisoformat(row["updated_at"])
        state.project_revision_id = row["revision_id"]
        state.evidence_pointers = {}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='revision_evidence'").fetchone():
            for path, digest in db.execute(
                "SELECT artifact_path, sha256 FROM revision_evidence WHERE revision_id = ?",
                (state.project_revision_id,),
            ):
                _validate_pointer(path, digest)
                state.evidence_pointers[path] = digest
        state.can_undo = row["depth"] > 0
        state.can_redo = bool(row["can_redo"])
        return state

    def _read(self, read: Callable[[sqlite3.Connection], _Result]) -> _Result:
        if self.db_path in _transactions.active or _publication.pending(self.project_dir):
            with self._transaction() as db:
                return read(db)
        return read_snapshot(self.db_path, read)

    def load(self) -> ProjectState:
        return self._read(self._load)

    def candidate_snapshot(self) -> tuple[ProjectState, dict | None]:
        """Read a revision and its alternatives from one SQLite snapshot."""
        def snapshot(db: sqlite3.Connection):
            state = self._load(db)
            return state, _candidate_trees.read(db, state)

        # A transaction owner can see its own changes. Independent readers do
        # not need a writer lock for recovery of unrelated filesystem aliases.
        active = _transactions.active.get(self.db_path)
        return snapshot(active) if active is not None else read_snapshot(self.db_path, snapshot)

    def restore_candidate_mirrors(self) -> None:
        """Repair interrupted post-commit JSON exports when reopening a project."""
        if (self.db_path not in _transactions.active
                and self._read(lambda db: _candidate_trees.needs_recovery(db, self.project_dir))):
            with self._transaction(write=True):
                pass  # The outer writer retries dirty mirrors after commit.

    def peek(self, *, redo: bool) -> ProjectState | None:
        """Read the adjacent revision and current version in one snapshot.

        The caller must still check that version when committing navigation.
        """
        def adjacent(db: sqlite3.Connection) -> ProjectState | None:
            row = db.execute(
                "SELECT t.depth FROM project p LEFT JOIN timeline t ON t.depth = p.depth + ?",
                (1 if redo else -1,),
            ).fetchone()
            if row is None:
                raise FileNotFoundError(f"No project in {self.project_dir}")
            return None if row[0] is None else self._load(db, depth=row[0])

        return self._read(adjacent)

    def original_state(self) -> ProjectState:
        """Read the import revision without moving the cursor or editing history.

        As with undo, project.version is the current optimistic version token.
        Verify immutable source bytes before handing the revision to a caller.
        """
        original = self._read(lambda db: self._load(db, depth=0))
        for source in original.files:
            if len(self.read_object(source.sha256)) != source.size_bytes:
                raise ValueError(f"Corrupt source object: size mismatch for {source.path}")
        return original

    def bind_evidence(
        self, *, project_revision_id: str, pointers: dict[str, str], expected_version: int,
        before_commit: Callable[[ProjectState], None] | None = None,
    ) -> ProjectState:
        """Attach content-addressed artifacts to the current revision without creating an edit."""
        # Verify immutable objects outside the SQLite writer lock. The revision
        # and optimistic version are checked under that lock after verification.
        pointers = pointers.copy()
        for path, digest in pointers.items():
            _validate_pointer(path, digest)
        for digest in set(pointers.values()):
            self.read_object(digest)
        with self._transaction(write=True) as db:
            state = self._load(db)
            if state.project.version != expected_version:
                raise VersionConflict(expected_version, state.project.version)
            if state.project_revision_id != project_revision_id:
                raise ValueError("Evidence belongs to a different project revision")
            for path, digest in pointers.items():
                db.execute(
                    """INSERT INTO revision_evidence (revision_id, artifact_path, sha256)
                       VALUES (?, ?, ?) ON CONFLICT(revision_id, artifact_path)
                       DO UPDATE SET sha256 = excluded.sha256""",
                    (project_revision_id, path, digest),
                )
                state.evidence_pointers[path] = digest
            if before_commit is not None:
                before_commit(state)
            return state

    def save(
        self, state: ProjectState, *, action: str, expected_version: int, proposal_id: str | None = None,
        rationale: str = "", actor: str = "author", candidate_hash: str = "", proposal_ids: list[str] | None = None,
        before_commit: Callable[[ProjectState], None] | None = None,
    ) -> ProjectState:
        return self._change(
            action, expected_version, state, proposal_id, rationale=rationale, actor=actor,
            candidate_hash=candidate_hash, proposal_ids=proposal_ids, before_commit=before_commit,
        )

    def sync_sources(
        self, state: ProjectState, objects: dict[str, bytes], *, expected_version: int,
        action: Literal["sync_external_source", "rollback_project"] = "sync_external_source",
        before_commit: Callable[[ProjectState], None] | None = None,
    ) -> ProjectState:
        """Commit a re-ingested manuscript and its complete file-ID-to-bytes mapping."""
        if not isinstance(objects, dict):
            raise ValueError("Expected a complete mapping of source file IDs to bytes")
        if action not in {"sync_external_source", "rollback_project"}:
            raise ValueError("Invalid source synchronization action")
        return self._change(action, expected_version, state, objects=objects.copy(), before_commit=before_commit)

    def undo(self, *, expected_version: int,
             before_commit: Callable[[ProjectState], None] | None = None) -> ProjectState:
        return self._change("undo", expected_version, before_commit=before_commit)

    def redo(self, *, expected_version: int,
             before_commit: Callable[[ProjectState], None] | None = None) -> ProjectState:
        return self._change("redo", expected_version, before_commit=before_commit)

    def _change(
        self,
        action: str,
        expected_version: int,
        state: ProjectState | None = None,
        proposal_id: str | None = None,
        *,
        rationale: str = "",
        actor: str = "author",
        candidate_hash: str = "",
        proposal_ids: list[str] | None = None,
        objects: dict[str, bytes] | None = None,
        before_commit: Callable[[ProjectState], None] | None = None,
    ) -> ProjectState:
        if objects is not None and state is not None:
            if not self.db_path.is_file():
                raise FileNotFoundError(self.db_path)
            paths = {source.path for source in state.files}
            if not paths or len(paths) != len(state.files):
                raise ValueError("Expected a nonempty source manifest with unique paths")
        with self._stage_objects(state, objects) as staged, self._transaction(write=True) as db:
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
                if (state.project_revision_id and state.project_revision_id != head["revision_id"]
                        and not (objects is not None and action == "rollback_project"
                                 and db.execute("SELECT 1 FROM timeline WHERE depth = 0 AND revision_id = ?",
                                                (state.project_revision_id,)).fetchone())):
                    raise ValueError("Edit belongs to a different project revision")
                if objects is None:
                    if state.files != self._revision_files(db, head["revision_id"]):
                        raise ValueError("Source manifest is immutable during ordinary saves")
                else:
                    for digest, path in staged.items():
                        self._publish_object(digest, path)
                db.execute("DELETE FROM timeline WHERE depth > ?", (depth,))
                depth += 1
                project = state.project.model_copy(update={
                    "version": version, "updated_at": now, "project_dir": str(self.project_dir),
                })
                payload = state.model_copy(update={"project": project}).model_dump_json(
                    exclude=_TRANSIENT_FIELDS
                )
                # Validate potentially mutated nested models once, keeping a
                # detached snapshot instead of fetching the same JSON again.
                saved = ProjectState.model_validate_json(payload)
                saved.can_undo = True
                self._append_revision(db, payload, depth)
            else:
                depth += -1 if action == "undo" else 1
            target = db.execute("SELECT revision_id FROM timeline WHERE depth = ?", (depth,)).fetchone()
            if target is None:
                return self._load(db)

            event = DecisionEvent(
                project_id=head["id"],
                action=action,
                proposal_id=proposal_id,
                proposal_ids=proposal_ids if proposal_ids is not None else ([proposal_id] if proposal_id else []),
                actor=actor,
                rationale=rationale,
                candidate_hash=candidate_hash,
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
                   (version, id, project_id, action, proposal_id, before_revision_id, after_revision_id,
                    created_at, rationale, actor, candidate_hash, proposal_ids)
                   VALUES (:version, :id, :project_id, :action, :proposal_id, :before_revision_id,
                           :after_revision_id, :created_at, :rationale, :actor, :candidate_hash, :proposal_ids)""",
                {**event.model_dump(mode="json"), "proposal_ids": json.dumps(event.proposal_ids)},
            )
            if state is None:
                saved = self._load(db)
            else:
                saved.project_revision_id = target[0]
            _candidate_trees.advance(db, head["revision_id"], saved, action)
            if before_commit is not None:
                before_commit(saved)
            return saved

    def history(self) -> list[DecisionEvent]:
        with self._transaction() as db:
            rows = db.execute("SELECT * FROM decision_events ORDER BY version")
            events = []
            for row in rows:
                data = dict(row)
                data["proposal_ids"] = json.loads(data.get("proposal_ids", "[]"))
                events.append(DecisionEvent.model_validate(data))
            return events
