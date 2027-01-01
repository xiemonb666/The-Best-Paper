"""Move manuscript-derived working files with source changes and history navigation.

Only the working copies are switched. The revision's capture is a content-addressed
manifest, separate from authenticated release evidence. Capturing an arbitrary
file must never grant it the authority of a verified certificate.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat
from typing import Literal

from paperstudio.models import ProjectState
from paperstudio.patch.export import _check_links, validated_source_paths

from . import _publication
from .store import ProjectStore, VersionConflict


_FILES = {
    "analysis/latest.json",
    "analysis/diagnosis_plan.json",
    "analysis/per_edit_scores.json",
    "analysis/score_packet_manifest.json",
    "citation_audit.json",
    "citations/audit.json",
    "v11/v11_snapshot.json",
    "v14/frozen_evidence.json",
}
_TREES = {"v8", "v10", "blind"}
_RESET = {"sync_external_source", "rollback_project"}


def _paths(names: dict[str, str]) -> dict[str, Path]:
    if not names:
        return {}
    paths = validated_source_paths((name, name) for name in names)
    for name, path in paths.items():
        # The orchestrator's immutable archive is already scoped by revision.
        if name in _FILES:
            continue
        if (len(path.parts) < 2 or path.parts[0] not in _TREES
                or path.parts[0] == "v10" and path.parts[1].casefold() == "revisions"):
            raise ValueError(f"Unexpected sidecar path: {name}")
    return paths


def _inventory(root: Path, *, archive: ProjectStore | None = None) -> dict[str, str]:
    refs: dict[str, str] = {}
    _check_links(root)
    if not root.exists():
        return refs

    def visit(path: Path, *, tree: bool) -> None:
        _check_links(path)
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:
            return
        name = path.relative_to(root).as_posix()
        if tree and stat.S_ISDIR(mode):
            for child in sorted(path.iterdir()):
                if name == "v10" and child.name.casefold() == "revisions":
                    continue
                visit(child, tree=True)
            return
        if not stat.S_ISREG(mode) or name in _TREES:
            raise ValueError(f"Invalid sidecar file or directory: {name}")
        data = path.read_bytes()
        refs[name] = digest = sha256(data).hexdigest()
        if archive is not None:
            archive._put_object(digest, data)

    for name in sorted(_FILES | _TREES):
        visit(root / name, tree=name in _TREES)
    return refs


def _manifest(state: ProjectState, refs: dict[str, str]) -> bytes:
    # Use the exact manuscript fingerprint consumed by diagnosis and citation audits.
    files = sorted((f.path, f.sha256) for f in state.files)
    manuscript = sha256(json.dumps(files, ensure_ascii=False).encode()).hexdigest()
    return json.dumps({
        "version": 1, "project_id": state.project.id,
        "project_revision_id": state.project_revision_id,
        "manuscript_sha256": manuscript, "files": refs,
    }, sort_keys=True, separators=(",", ":")).encode()


def _read(store: ProjectStore, db: sqlite3.Connection, state: ProjectState) -> dict[str, str]:
    row = db.execute("SELECT manifest_sha256 FROM revision_sidecars WHERE revision_id = ?",
                     (state.project_revision_id,)).fetchone()
    if row is None:  # Legacy projects have no capture for this revision.
        return {}
    raw = store.read_object(row[0])
    manifest = json.loads(raw)
    refs = manifest.get("files") if isinstance(manifest, dict) else None
    if (not isinstance(refs, dict) or not all(isinstance(d, str) for d in refs.values())
            or raw != _manifest(state, refs)):
        raise ValueError("Sidecar manifest does not match the target manuscript and revision")
    return refs


def _group(path: Path) -> Path:
    # Swap entire subtrees, so a file on one revision may be a directory on another.
    if path.parts[0] in {"v8", "blind"}:
        return Path(path.parts[0])
    if path.parts[0] == "v10":
        return Path(*path.parts[:2])
    return path


def _install(source: Path, target: Path) -> None:
    """Publish only into a vacant slot, including on case-insensitive volumes."""
    _check_links(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(target)
    if os.name == "nt" or source.is_dir():
        # NT rename fails if the target exists. POSIX cannot replace a
        # non-empty directory with another directory.
        source.rename(target)
    else:
        os.link(source, target)
        source.unlink()


def _restore_missing(previous: Path, active: Path) -> None:
    """Merge a displaced subtree back without clobbering an external writer."""
    _check_links(previous)
    _check_links(active)
    if not previous.exists():
        return
    try:
        _install(previous, active)
    except FileExistsError:
        if previous.is_dir() and active.is_dir():
            for child in previous.iterdir():
                _restore_missing(child, active / child.name)


def _rollback_sidecars(project: Path, stage: Path, record: dict) -> None:
    root = project / "artifacts"
    current, target = record["current"], record["target"]
    prior, incoming = _paths(current), _paths(target)
    groups = {_group(p) for p in [*prior.values(), *incoming.values()]}
    for rel in sorted(groups, reverse=True):
        old, new, active = stage / "previous" / rel, stage / "incoming" / rel, root / rel
        for path in (old, new, active):
            _check_links(path)
        if not old.exists() and any(_group(p) == rel for p in prior.values()):
            # Not moved yet, or already restored on a previous recovery pass.
            continue
        if not new.exists() or (active.is_file() and new.is_file() and new.samefile(active)):
            # Only withdraw the bytes we published. A legacy producer may have
            # created or changed any file since the swap, including during undo.
            for name, path in incoming.items():
                if _group(path) != rel:
                    continue
                visible = root / path
                moved = stage / "retired" / path
                _check_links(visible)
                _check_links(moved)
                # A prior recovery pass may already have restored the old
                # file with identical bytes while merging a concurrent edit.
                if moved.exists():
                    continue
                if not visible.is_file() or sha256(visible.read_bytes()).hexdigest() != target[name]:
                    continue
                moved.parent.mkdir(parents=True, exist_ok=True)
                visible.replace(moved)
                if sha256(moved.read_bytes()).hexdigest() != target[name]:
                    _restore_missing(moved, visible)
                parent = visible.parent
                while parent == active or active in parent.parents:
                    with suppress(OSError):
                        parent.rmdir()
                    parent = parent.parent
        _restore_missing(old, active)


def _switch(store: ProjectStore, current: dict[str, str], target: dict[str, str]) -> None:
    root = store.project_dir / "artifacts"
    incoming = _paths(target)
    groups = {_group(path) for path in [*_paths(current).values(), *incoming.values()]}
    stage = store._publication_stage()
    # Check every object and path before moving even the first active copy.
    for name, rel in incoming.items():
        path = stage / "incoming" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(store.read_object(target[name]))
            out.flush()
            os.fsync(out.fileno())
    if _inventory(root) != current:
        raise ValueError("Sidecars changed during source synchronization")
    _publication.arm(stage, kind="sidecars", current=current, target=target)
    for rel in sorted(groups):
        active, old, new = root / rel, stage / "previous" / rel, stage / "incoming" / rel
        _check_links(active)
        if active.exists():
            old.parent.mkdir(parents=True, exist_ok=True)
            active.replace(old)
        if new.exists():
            try:
                _install(new, active)
            except FileExistsError as exc:
                raise ValueError("Sidecars changed during source synchronization") from exc
    if _inventory(stage / "previous") != current or _inventory(root) != target:
        raise ValueError("Sidecars changed during source synchronization")


@contextmanager
def sidecar_transition(
    store: ProjectStore, previous: ProjectState, *,
    action: Literal["sync_external_source", "rollback_project", "undo", "redo"],
) -> Iterator[Callable[[ProjectState], None]]:
    """Offer a before_commit hook, keeping backups until SQLite commits.

    Both directions capture the departing working files. This also preserves
    sidecars generated after sync and before the author presses Undo.
    """
    with store.atomic() as head:
        if head.project.version != previous.project.version:
            raise VersionConflict(previous.project.version, head.project.version)
        if head.project.id != previous.project.id or head.project_revision_id != previous.project_revision_id:
            raise ValueError("Sidecars belong to a different project revision")

        def publish(saved: ProjectState) -> None:
            with store._transaction(write=True) as db:
                if action not in _RESET:
                    # Identical source bytes can still cross a rollback boundary.
                    edge = (head.project_revision_id, saved.project_revision_id)
                    if not db.execute(
                        """SELECT 1 FROM decision_events
                           WHERE before_revision_id = ? AND after_revision_id = ?
                           AND action IN ('sync_external_source', 'rollback_project') LIMIT 1""",
                        edge[::-1] if action == "undo" else edge,
                    ).fetchone():
                        return
                db.execute("""CREATE TABLE IF NOT EXISTS revision_sidecars (
                    revision_id TEXT PRIMARY KEY REFERENCES revisions(id),
                    manifest_sha256 TEXT NOT NULL
                )""")
                current = _inventory(store.project_dir / "artifacts", archive=store)
                raw = _manifest(head, current)
                digest = sha256(raw).hexdigest()
                store._put_object(digest, raw)
                db.execute(
                    """INSERT INTO revision_sidecars (revision_id, manifest_sha256) VALUES (?, ?)
                       ON CONFLICT(revision_id) DO UPDATE SET manifest_sha256 = excluded.manifest_sha256""",
                    (head.project_revision_id, digest),
                )
                target = {} if action in _RESET else _read(store, db, saved)
                if current or target:
                    _switch(store, current, target)

        yield publish
