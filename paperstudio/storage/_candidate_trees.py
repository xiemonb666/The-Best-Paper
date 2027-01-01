"""Persist proposal batches with their revisions. JSON files are inspection copies."""
from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from paperstudio.models import ProjectState, Proposal
from paperstudio.patch.export import _check_links


_RESET = {"regenerate", "add_proposals", "remove_proposal", "sync_external_source", "rollback_project"}


def directory(project: Path) -> Path:
    root = project / "artifacts" / "analysis" / "candidate_tree"
    _check_links(root)
    return root


def write_bytes(path: Path, data: bytes) -> None:
    _check_links(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _ids(state: ProjectState) -> str:
    return json.dumps([p.id for p in state.proposals])


def encode(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


class RankedProposals(list[Proposal]):
    """Carry the exact standalone ranking to add_proposals, even for equal winners."""

    def __init__(self, proposals: list[Proposal], preview: bytes):
        super().__init__(proposals)
        self.preview = preview
        self._originals = [p.model_dump_json(round_trip=True) for p in self]

    def ranking(self, state: ProjectState) -> dict | None:
        tree = json.loads(self.preview)
        if (tree["project_revision_id"] == state.project_revision_id and tree["version"] == state.project.version
                and self._originals == [p.model_dump_json(round_trip=True) for p in self]):
            return tree
        return None


def _installed(db: sqlite3.Connection) -> bool:
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='candidate_batches'").fetchone())


def _legacy(db: sqlite3.Connection, root: Path):
    """Recover archived rankings using the event that *created* each revision.

    The old latest.json may refer to a future (undone) or discarded branch.
    Neither the current version nor matching winners identify the right batch.
    """
    archives = {}
    for path in root.glob("*.json"):
        if not re.fullmatch(r"[0-9a-f]{64}\.json", path.name):
            continue
        try:
            _check_links(path)
            tree = json.loads(path.read_bytes())
            version = tree["version"]
            if (tree["status"] != "selected" or tree["tree_id"] != path.stem
                    or not isinstance(version, int) or not isinstance(tree["candidates"], list)):
                continue
            # Standalone previews used the version before submission. A ranked
            # and submitted archive has a tree ID from exactly one version earlier.
            ids = [r["candidate_id"] for r in tree["candidates"]
                   if not (r["parent_candidate_id"] and r["candidate_id"] == hashlib.sha256(
                       encode([path.stem, "revive", r["parent_candidate_id"]])).hexdigest())]
            expected = [tree["project_id"], version - 1, tree["source_sha256"], tree["stage"], ids]
            if hashlib.sha256(encode(expected)).hexdigest() == path.stem:
                archives[version] = tree if version not in archives else None  # Ignore ambiguous archives.
        except (OSError, ValueError, TypeError, KeyError):
            continue  # A corrupt legacy cache must not prevent manuscript edits.

    batch = None
    for depth, revision, action, version in db.execute(
        """SELECT t.depth, t.revision_id, e.action, e.version FROM timeline t
           JOIN decision_events e ON e.after_revision_id=t.revision_id
           WHERE e.action NOT IN ('undo', 'redo') ORDER BY t.depth"""
    ):
        if action in _RESET:
            batch = archives.get(version) if action == "regenerate" else None
        if batch:
            yield depth, revision, batch


def install(db: sqlite3.Connection, store) -> bool:
    if _installed(db):
        return False
    db.execute("""CREATE TABLE candidate_batches (
        batch_id TEXT PRIMARY KEY REFERENCES revisions(id),
        proposal_ids TEXT NOT NULL,
        payload BLOB NOT NULL,
        dirty INTEGER NOT NULL DEFAULT 1
    )""")
    db.execute("CREATE INDEX dirty_candidate_batches ON candidate_batches(dirty) WHERE dirty=1")
    db.execute("""CREATE TABLE revision_candidates (
        revision_id TEXT PRIMARY KEY REFERENCES revisions(id),
        batch_id TEXT NOT NULL REFERENCES candidate_batches(batch_id)
    )""")
    root = directory(store.project_dir)
    if not root.exists():
        return False
    previous = batch_id = None
    for depth, revision, tree in _legacy(db, root):
        if tree is not previous:
            previous = tree
            state = store._load(db, depth=depth)
            state.project.version = tree["version"]
            try:
                bind(db, state, tree)
            except (ValueError, TypeError, KeyError):
                batch_id = None
            else:
                batch_id = revision
        elif batch_id:
            db.execute("INSERT INTO revision_candidates VALUES (?, ?)", (revision, batch_id))
    return True


def read(db: sqlite3.Connection, state: ProjectState) -> dict | None:
    if not _installed(db):
        return None
    row = db.execute(
        """SELECT payload FROM revision_candidates JOIN candidate_batches USING(batch_id)
           WHERE revision_id=? AND proposal_ids=?""", (state.project_revision_id, _ids(state)),
    ).fetchone()
    return json.loads(row[0]) if row else None


def bind(db: sqlite3.Connection, state: ProjectState, tree: dict) -> None:
    revision = state.project_revision_id
    selected = {r["proposal_id"] for r in tree["candidates"] if r["status"] == "selected" and r["proposal_id"]}
    source = sorted((f.path, f.sha256) for f in state.files)
    if (tree["project_id"] != state.project.id or tree["source_sha256"] != hashlib.sha256(encode(source)).hexdigest()
            or not re.fullmatch("[0-9a-f]{64}", tree["tree_id"])
            or not selected.issubset(p.id for p in state.proposals)):
        raise ValueError("Candidate tree does not match the saved proposal batch")
    tree = {**tree, "status": "selected", "version": state.project.version, "project_revision_id": revision}
    db.execute(
        "INSERT INTO candidate_batches (batch_id, proposal_ids, payload) VALUES (?, ?, ?)",
        (revision, _ids(state), encode(tree)),
    )
    db.execute("INSERT INTO revision_candidates VALUES (?, ?)", (revision, revision))


def revive(db: sqlite3.Connection, state: ProjectState, tree: dict) -> None:
    db.execute(
        """UPDATE candidate_batches SET payload=?, dirty=1
           WHERE batch_id=(SELECT batch_id FROM revision_candidates WHERE revision_id=?)""",
        (encode(tree), state.project_revision_id),
    )


def advance(db: sqlite3.Connection, previous: str, saved: ProjectState, action: str) -> None:
    """Navigate existing links, or inherit one only within the same batch."""
    revision = saved.project_revision_id
    if action not in _RESET | {"undo", "redo"}:
        db.execute(
            """INSERT INTO revision_candidates
               SELECT ?, batch_id FROM revision_candidates JOIN candidate_batches USING(batch_id)
               WHERE revision_id=? AND proposal_ids=?""",
            (revision, previous, _ids(saved)),
        )
        return
    db.execute(
        """UPDATE candidate_batches SET dirty=1
           WHERE batch_id IN (SELECT batch_id FROM revision_candidates WHERE revision_id IN (?, ?))""",
        (previous, revision),
    )


def pending(db: sqlite3.Connection) -> bool:
    return bool(db.execute("SELECT 1 FROM candidate_batches WHERE dirty=1 LIMIT 1").fetchone())


def needs_recovery(db: sqlite3.Connection, project: Path) -> bool:
    return pending(db) if _installed(db) else directory(project).is_dir()


def prepare(project: Path, db: sqlite3.Connection) -> bool:
    if not pending(db):
        return False
    # Windows readers can deny replacement. Check the real destination before
    # committing while leaving only the previous committed bytes visible.
    path = directory(project) / "latest.json"
    _check_links(path)
    if path.exists():
        write_bytes(path, path.read_bytes())
    return True


def refresh(project: Path, db: sqlite3.Connection) -> None:
    """Publish only committed bytes. Retry interrupted cache writes on reopen."""
    try:
        with db:
            # A faster writer may have advanced. Resolve the current head again
            # under the writer lock instead of publishing a stale alias.
            db.execute("BEGIN IMMEDIATE")
            root = directory(project)
            for payload, in db.execute("SELECT payload FROM candidate_batches WHERE dirty=1"):
                tree_id = json.loads(payload)["tree_id"]
                if not re.fullmatch("[0-9a-f]{64}", tree_id):
                    raise ValueError("Invalid candidate tree identifier")
                write_bytes(root / (tree_id + ".json"), payload)
            latest = root / "latest.json"
            _check_links(latest)
            row = db.execute(
                """SELECT payload FROM project JOIN timeline USING(depth)
                   JOIN revision_candidates USING(revision_id) JOIN candidate_batches USING(batch_id)"""
            ).fetchone()
            if row:
                write_bytes(latest, row[0])
            else:
                latest.unlink(missing_ok=True)
            db.execute("UPDATE candidate_batches SET dirty=0 WHERE dirty=1")
    except (OSError, sqlite3.Error, ValueError):
        logging.getLogger(__name__).warning("Could not refresh committed candidate tree mirrors", exc_info=True)
