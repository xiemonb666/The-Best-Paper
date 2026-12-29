"""Connection policy shared by the manuscript and private provider ledgers."""

import sqlite3


def configure_checkpoints(db: sqlite3.Connection) -> None:
    # https://sqlite.org/wal.html#the_wal_reset_bug
    # Each store opens a connection only for the duration of one operation.
    # On affected builds leave checkpointing to the last connection's exclusive
    # close, avoiding a passive checkpoint racing another writer. The WAL can
    # grow while a separate long-lived connection keeps the database open.
    version = sqlite3.sqlite_version_info
    if version < (3, 51, 3) and version not in {(3, 44, 6), (3, 50, 7)}:
        db.execute("PRAGMA wal_autocheckpoint = 0")
