"""Durable bot controls. No prompts, replies, or provider credentials in the ledger."""
from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

from ._shared.sqlite import connect
from .config import Config


class Halt(Exception):
    """The current round must not issue any more requests."""


def memory_path(config: Config, channel_id: int) -> str:
    # Legacy rows have no trustworthy scope. Never adopt them implicitly.
    session = config.club_session
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", session):
        raise ValueError("CLUB_SESSION must be 1–48 letters, numbers, underscores or hyphens.")
    ids = (config.guild_id, config.owner_id, channel_id)
    if not all(isinstance(i, int) and i > 0 for i in ids):
        raise ValueError("A server, owner and channel are required for bot memory.")
    # Hex preserves case distinctions even on case-insensitive filesystems.
    suffix = ".".join(map(str, ids)) + "." + session.encode().hex()
    return str(Path(config.db_path).with_name(Path(config.db_path).name + "." + suffix + ".db"))


def today() -> str:
    return datetime.now(UTC).date().isoformat()


class Budget:
    """One durable allowance per DB_PATH, with a fresh local counter per run."""

    def __init__(self, config: Config):
        self.config = config
        self.path = config.db_path
        if min(config.club_daily_limit, config.club_run_limit) < 0:
            raise ValueError("Club request limits must be nonnegative.")
        if config.scrape_interval_hours < 1:
            raise ValueError("SCRAPE_INTERVAL_HOURS must be at least 1.")
        self.used = 0
        self.failed = 0
        self.epoch = None

    def setup(self):
        with connect(self.path) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS club_daily (
                    day TEXT PRIMARY KEY, attempts INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS club_control (
                    id INTEGER PRIMARY KEY CHECK(id=1), paused INTEGER NOT NULL,
                    failures INTEGER NOT NULL, epoch INTEGER NOT NULL
                );
                INSERT OR IGNORE INTO club_control VALUES (1, 0, 0, 0);
                CREATE TABLE IF NOT EXISTS club_events (
                    message_id TEXT PRIMARY KEY
                );
            """)

    def set_paused(self, paused: bool):
        with connect(self.path) as conn:
            conn.execute("UPDATE club_control SET paused=?, failures=0, epoch=epoch+1",
                         (paused,))

    def status(self) -> str:
        with connect(self.path) as conn:
            paused = conn.execute("SELECT paused FROM club_control").fetchone()[0]
            daily = conn.execute("SELECT attempts FROM club_daily WHERE day=?", (today(),)).fetchone()
        return (f"Requests today (UTC): {daily[0] if daily else 0}/{self.config.club_daily_limit}. "
                f"Per run: {self.config.club_run_limit}. "
                + ("Paused. Use !club resume." if paused else "Enabled."))

    def begin(self, message_id=None):
        self.used = self.failed = 0
        with connect(self.path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            self.epoch = conn.execute("SELECT epoch FROM club_control").fetchone()[0]
            self._check(conn)
            self._available(conn)
            if message_id is not None:
                if not conn.execute("INSERT OR IGNORE INTO club_events VALUES (?)",
                                    (str(message_id),)).rowcount:
                    raise Halt("Duplicate Discord event ignored.")

    def _check(self, conn):
        row = conn.execute("SELECT paused, epoch FROM club_control").fetchone()
        if row["paused"] or row["epoch"] != self.epoch:
            raise Halt("Club paused or controls changed. Check !club status.")

    def _available(self, conn):
        if self.used >= self.config.club_run_limit:
            raise Halt("Per-run request limit reached.")
        row = conn.execute("SELECT attempts FROM club_daily WHERE day=?", (today(),)).fetchone()
        if (row[0] if row else 0) >= self.config.club_daily_limit:
            raise Halt("Daily request limit reached.")

    def check(self):
        with connect(self.path) as conn:
            self._check(conn)
            self._available(conn)

    def reserve(self):
        if self.used >= self.config.club_run_limit:
            raise Halt("Per-run request limit reached.")
        with connect(self.path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._check(conn)
            day = today()
            conn.execute("INSERT OR IGNORE INTO club_daily VALUES (?, 0)", (day,))
            if not conn.execute(
                "UPDATE club_daily SET attempts=attempts+1 WHERE day=? AND attempts<?",
                (day, self.config.club_daily_limit),
            ).rowcount:
                raise Halt("Daily request limit reached.")
        self.used += 1

    def record(self, success: bool):
        with connect(self.path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._check(conn)
            if success:
                conn.execute("UPDATE club_control SET failures=0")
                return
            self.failed += 1
            conn.execute("UPDATE club_control SET failures=failures+1")
            tripped = conn.execute(
                "UPDATE club_control SET paused=1, epoch=epoch+1 WHERE failures>=3"
            ).rowcount
        if tripped:
            raise Halt("Paused after three consecutive failed generations. Check !club status.")
