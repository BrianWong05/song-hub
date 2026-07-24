import sqlite3
from pathlib import Path
from typing import Any

MIGRATIONS: list[list[str]] = [
    # v1 — schema bookkeeping only
    [],
    # v2 — Library Tracks and Download Jobs
    [
        """CREATE TABLE tracks (
            id INTEGER PRIMARY KEY,
            video_id TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            artist TEXT NOT NULL,
            album TEXT NOT NULL DEFAULT ''
        )""",
        """CREATE TABLE jobs (
            id INTEGER PRIMARY KEY,
            video_id TEXT NOT NULL,
            title TEXT NOT NULL,
            artist TEXT NOT NULL,
            album TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'queued',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )""",
    ],
]

SCHEMA_VERSION = len(MIGRATIONS)

ACTIVE_JOB_STATUSES = ("queued",)


def connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def init_db(path: Path) -> None:
    with connect(path) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        row = connection.execute("SELECT version FROM schema_version").fetchone()
        current = row["version"] if row else 0
        for version in range(current, SCHEMA_VERSION):
            for statement in MIGRATIONS[version]:
                connection.execute(statement)
        if row:
            connection.execute("UPDATE schema_version SET version = ?", (SCHEMA_VERSION,))
        else:
            connection.execute("INSERT INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION,))


def job_payload(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def insert_job(connection: sqlite3.Connection, video_id: str, title: str, artist: str, album: str) -> dict[str, Any]:
    cursor = connection.execute(
        "INSERT INTO jobs (video_id, title, artist, album) VALUES (?, ?, ?, ?)",
        (video_id, title, artist, album),
    )
    row = connection.execute("SELECT * FROM jobs WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return job_payload(row)


def insert_track(connection: sqlite3.Connection, video_id: str, title: str, artist: str, album: str) -> dict[str, Any]:
    cursor = connection.execute(
        "INSERT INTO tracks (video_id, title, artist, album) VALUES (?, ?, ?, ?)",
        (video_id, title, artist, album),
    )
    row = connection.execute("SELECT * FROM tracks WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def list_jobs(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute("SELECT * FROM jobs ORDER BY id").fetchall()
    return [job_payload(row) for row in rows]


def list_tracks(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute("SELECT * FROM tracks ORDER BY id").fetchall()
    return [dict(row) for row in rows]


def find_track(connection: sqlite3.Connection, video_id: str) -> dict[str, Any] | None:
    row = connection.execute("SELECT * FROM tracks WHERE video_id = ?", (video_id,)).fetchone()
    return dict(row) if row else None


def find_active_job(connection: sqlite3.Connection, video_id: str) -> dict[str, Any] | None:
    placeholders = ",".join("?" for _ in ACTIVE_JOB_STATUSES)
    row = connection.execute(
        f"SELECT * FROM jobs WHERE video_id = ? AND status IN ({placeholders})",
        (video_id, *ACTIVE_JOB_STATUSES),
    ).fetchone()
    return job_payload(row) if row else None
