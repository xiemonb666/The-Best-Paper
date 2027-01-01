"""Pair reversible artifact publication with the enclosing SQLite transaction.

An on-disk intent precedes every visible change. Its token is inserted in
SQLite in the *same* transaction as the revision. On restart the writer lock
excludes live publishers and the committed tokens distinguish interrupted
swaps from interrupted cleanup, even for repairs that do not change version.
"""

from __future__ import annotations

from contextlib import suppress
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
from uuid import uuid4

from paperstudio.patch.export import _check_links


_ROOT = ".artifact-transactions"


def pending(project: Path) -> list[Path]:
    root = project / _ROOT
    if not root.exists():
        return []
    _check_links(root)
    try:
        return sorted(p for p in root.iterdir() if re.fullmatch(r"[0-9]{8}-[0-9a-f]{32}", p.name))
    except FileNotFoundError:  # Another handle finished housekeeping.
        return []


def stage(project: Path, db: sqlite3.Connection, jobs: list[Path]) -> Path:
    root = project / _ROOT
    _check_links(root)
    token = f"{len(jobs):08d}-{uuid4().hex}"
    db.execute("CREATE TABLE IF NOT EXISTS artifact_publications (token TEXT PRIMARY KEY)")
    if not jobs:
        # Never discard the proof of commit for a locked, undeletable backup.
        retained = {directory.name for directory in pending(project)}
        db.executemany("DELETE FROM artifact_publications WHERE token = ?", [
            (key,) for key, in db.execute("SELECT token FROM artifact_publications")
            if key not in retained
        ])
    db.execute("INSERT INTO artifact_publications VALUES (?)", (token,))
    directory = root / token
    directory.mkdir(parents=True)
    jobs.append(directory)
    return directory


def _sync_dir(path: Path) -> None:
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def arm(directory: Path, **intent) -> None:
    tmp = directory / "intent.tmp"
    with tmp.open("xb") as out:
        out.write(json.dumps(intent, sort_keys=True).encode())
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(directory / "intent.json")
    for path in (directory, directory.parent, directory.parent.parent):
        _sync_dir(path)


def cleanup(directory: Path) -> None:
    # This runs after the decision is final. A Windows file sharing violation
    # can delay reclamation until the next open, never trigger compensation.
    with suppress(OSError):
        shutil.rmtree(directory)
        directory.parent.rmdir()


def compensate(project: Path, jobs: list[Path]) -> None:
    from .sidecars import _rollback_sidecars
    from .snapshot import _rollback_layout

    for directory in reversed(jobs):
        intent = directory / "intent.json"
        _check_links(intent)
        if intent.is_file():
            record = json.loads(intent.read_bytes())
            if record["kind"] == "layout":
                _rollback_layout(project, directory, record)
            elif record["kind"] == "sidecars":
                _rollback_sidecars(project, directory, record)
            elif record["kind"] == "candidate_tree":
                from paperstudio.editorial.candidate_tree import _rollback_tree

                _rollback_tree(project, directory, record)
            else:
                raise ValueError("Unknown artifact recovery record")
            # The restoration is idempotent until this durable disarm.
            intent.unlink()
            _sync_dir(directory)
        cleanup(directory)


def recover(project: Path, db: sqlite3.Connection) -> None:
    """Called only under BEGIN IMMEDIATE, before admitting the next writer."""
    jobs = pending(project)
    if not jobs:
        return
    committed = set()
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='artifact_publications'").fetchone():
        committed = {token for token, in db.execute("SELECT token FROM artifact_publications")}
    for directory in jobs:
        _check_links(directory)
        if directory.name in committed:
            cleanup(directory)
    interrupted = [directory for directory in jobs if directory.name not in committed]
    if interrupted:
        compensate(project, interrupted)
