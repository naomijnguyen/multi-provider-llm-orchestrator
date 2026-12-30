# Copied from the shared library. Make changes there, not here.
"""A SQLite connection that saves on success and always closes."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def connect(path: str) -> Iterator[sqlite3.Connection]:
    """Open a database. Rows can be read by column name.

    WAL and full sync protect the file when a timed job and a command write
    close together. Each project keeps its own tables.
    """
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
