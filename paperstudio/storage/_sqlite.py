"""Connection policy shared by the manuscript and private provider ledgers."""

import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import TypeVar


BUSY_TIMEOUT_MS = 15_000
_Result = TypeVar("_Result")


def _idle_stamp(path: Path) -> tuple[int, int, int, int] | None:
    info = path.stat()
    if any(Path(f"{path}{suffix}").exists() for suffix in ("-wal", "-journal")):
        return None
    return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def read_snapshot(path: Path, read: Callable[[sqlite3.Connection], _Result]) -> _Result:
    """Run a pure query against one committed snapshot without opening a writer.

    SQLite mode=ro can create an empty WAL and shared index on a closed
    database. Only use immutable mode when there is no journal, and discard
    the result if a writer appeared during the read. Live databases need
    SQLite's ordinary locking to see committed pages still in the WAL.
    """
    uri = path.absolute().as_uri() + "?mode=ro"

    def query(address: str) -> _Result:
        with closing(sqlite3.connect(address, uri=True, isolation_level=None,
                                     timeout=BUSY_TIMEOUT_MS / 1000)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only = ON")
            db.execute("BEGIN")
            return read(db)

    before = _idle_stamp(path)
    if before is not None:
        try:
            result = query(uri + "&immutable=1")
        except (sqlite3.DatabaseError, ValueError):
            if _idle_stamp(path) == before:
                raise
        else:
            if _idle_stamp(path) == before:
                return result
    return query(uri)


def enable_wal(db: sqlite3.Connection) -> None:
    """Upgrade legacy rollback journals before starting a write transaction."""
    # Journal changes require an exclusive lock. SQLite can return SQLITE_BUSY
    # immediately during a simultaneous upgrade despite the busy handler.
    deadline = time.monotonic() + BUSY_TIMEOUT_MS / 1000
    while True:
        try:
            mode = db.execute("PRAGMA journal_mode = WAL").fetchone()[0]
        except sqlite3.OperationalError as exc:
            if (getattr(exc, "sqlite_errorcode", 0) & 0xff) != sqlite3.SQLITE_BUSY or time.monotonic() >= deadline:
                raise
            time.sleep(0.025)
        else:
            if mode != "wal":
                raise RuntimeError("Could not enable SQLite WAL mode")
            return


def configure_checkpoints(db: sqlite3.Connection) -> None:
    db.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    # https://sqlite.org/wal.html#the_wal_reset_bug
    # Each store opens a connection only for the duration of one operation.
    # On affected builds leave checkpointing to the last connection's exclusive
    # close, avoiding a passive checkpoint racing another writer. The WAL can
    # grow while a separate long-lived connection keeps the database open.
    version = sqlite3.sqlite_version_info
    if version < (3, 51, 3) and version not in {(3, 44, 6), (3, 50, 7)}:
        db.execute("PRAGMA wal_autocheckpoint = 0")
