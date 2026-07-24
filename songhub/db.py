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
    # v3 — pipeline stages, failure taxonomy, track file paths
    [
        "ALTER TABLE jobs ADD COLUMN stage TEXT",
        "ALTER TABLE jobs ADD COLUMN category TEXT",
        "ALTER TABLE jobs ADD COLUMN detail TEXT",
        "ALTER TABLE jobs ADD COLUMN error_output TEXT",
        "ALTER TABLE jobs ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE tracks ADD COLUMN path TEXT NOT NULL DEFAULT ''",
    ],
    # v4 — Lyrics Resolution status on Library Tracks
    [
        "ALTER TABLE tracks ADD COLUMN lyrics_status TEXT NOT NULL DEFAULT 'missing'",
    ],
]

SCHEMA_VERSION = len(MIGRATIONS)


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


def insert_job(connection: sqlite3.Connection, video_id: str, title: str, artist: str, album: str) -> dict[str, Any]:
    cursor = connection.execute(
        "INSERT INTO jobs (video_id, title, artist, album) VALUES (?, ?, ?, ?)",
        (video_id, title, artist, album),
    )
    row = connection.execute("SELECT * FROM jobs WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def insert_track(
    connection: sqlite3.Connection, video_id: str, title: str, artist: str, album: str, path: str = ""
) -> dict[str, Any]:
    cursor = connection.execute(
        "INSERT INTO tracks (video_id, title, artist, album, path) VALUES (?, ?, ?, ?, ?)",
        (video_id, title, artist, album, path),
    )
    row = connection.execute("SELECT * FROM tracks WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def list_jobs(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute("SELECT * FROM jobs ORDER BY id").fetchall()
    return [dict(row) for row in rows]


def list_tracks(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute("SELECT * FROM tracks ORDER BY id").fetchall()
    return [dict(row) for row in rows]


def find_track(connection: sqlite3.Connection, video_id: str) -> dict[str, Any] | None:
    row = connection.execute("SELECT * FROM tracks WHERE video_id = ?", (video_id,)).fetchone()
    return dict(row) if row else None


def find_active_job(connection: sqlite3.Connection, video_id: str) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT * FROM jobs WHERE video_id = ? AND status IN ('queued', 'running')",
        (video_id,),
    ).fetchone()
    return dict(row) if row else None


def next_queued_job(connection: sqlite3.Connection) -> dict[str, Any] | None:
    row = connection.execute("SELECT * FROM jobs WHERE status = 'queued' ORDER BY id LIMIT 1").fetchone()
    return dict(row) if row else None


def get_job(connection: sqlite3.Connection, job_id: int) -> dict[str, Any] | None:
    row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(row) if row else None


def _update(connection: sqlite3.Connection, table: str, row_id: int, fields: dict[str, Any]) -> None:
    assignments = ", ".join(f"{name} = ?" for name in fields)
    connection.execute(f"UPDATE {table} SET {assignments} WHERE id = ?", (*fields.values(), row_id))


def update_job(connection: sqlite3.Connection, job_id: int, **fields: Any) -> None:
    _update(connection, "jobs", job_id, fields)


def update_track(connection: sqlite3.Connection, track_id: int, **fields: Any) -> None:
    _update(connection, "tracks", track_id, fields)


def get_track(connection: sqlite3.Connection, track_id: int) -> dict[str, Any] | None:
    row = connection.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()
    return dict(row) if row else None


def delete_track(connection: sqlite3.Connection, track_id: int) -> None:
    connection.execute("DELETE FROM tracks WHERE id = ?", (track_id,))


def mark_running_jobs_interrupted(connection: sqlite3.Connection) -> None:
    connection.execute(
        "UPDATE jobs SET status = 'interrupted', stage = NULL WHERE status = 'running'"
    )
