import json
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
    # v5 — Lyrics Candidates with provenance
    [
        """CREATE TABLE lyrics_candidates (
            id INTEGER PRIMARY KEY,
            track_id INTEGER NOT NULL REFERENCES tracks(id),
            source_type TEXT NOT NULL,
            source_id TEXT NOT NULL,
            synchronized INTEGER NOT NULL,
            original_text TEXT NOT NULL,
            display_text TEXT NOT NULL,
            converted INTEGER NOT NULL,
            retrieved_at TEXT NOT NULL DEFAULT (datetime('now'))
        )""",
    ],
    # v6 — cached speech evidence, keyed by video id + audio content hash
    [
        """CREATE TABLE stt_evidence (
            video_id TEXT NOT NULL,
            audio_sha256 TEXT NOT NULL,
            model TEXT,
            observations TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (video_id, audio_sha256)
        )""",
    ],
    # v7 — Alignment Verifier verdicts on Lyrics Candidates
    [
        "ALTER TABLE lyrics_candidates ADD COLUMN verdict TEXT",
        "ALTER TABLE lyrics_candidates ADD COLUMN reason TEXT",
        "ALTER TABLE lyrics_candidates ADD COLUMN applied_offset REAL",
        "ALTER TABLE lyrics_candidates ADD COLUMN fitted_scale REAL",
        "ALTER TABLE lyrics_candidates ADD COLUMN similarity REAL",
        "ALTER TABLE lyrics_candidates ADD COLUMN anchor_count INTEGER",
        "ALTER TABLE lyrics_candidates ADD COLUMN span REAL",
        "ALTER TABLE lyrics_candidates ADD COLUMN residual_fraction REAL",
        "ALTER TABLE lyrics_candidates ADD COLUMN preview_anchors TEXT",
    ],
    # v8 — the user's explicit keep-MP3-without-lyrics choice
    [
        "ALTER TABLE tracks ADD COLUMN lyrics_declined INTEGER NOT NULL DEFAULT 0",
    ],
    # v9 — app settings (first use: soft-remembered export volume)
    [
        "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    ],
    # v10 — identity becomes a namespaced source reference (#28). The literal
    # prefix is deliberate: this migration describes what the rows held in
    # 2026-07, so it must not follow a constant that later moves.
    [
        "ALTER TABLE tracks RENAME COLUMN video_id TO source_ref",
        "UPDATE tracks SET source_ref = 'youtube:' || source_ref",
        "ALTER TABLE jobs RENAME COLUMN video_id TO source_ref",
        "UPDATE jobs SET source_ref = 'youtube:' || source_ref",
        "ALTER TABLE stt_evidence RENAME COLUMN video_id TO source_ref",
        "UPDATE stt_evidence SET source_ref = 'youtube:' || source_ref",
    ],
    # v11 — a Download Job carries the link it is fetched from (#29): only
    # YouTube's locator can be rebuilt from an identifier, so every other
    # Audio Source's has to be remembered
    [
        "ALTER TABLE jobs ADD COLUMN url TEXT NOT NULL DEFAULT ''",
        # every row that predates this column is YouTube's, and YouTube is the
        # one Audio Source whose locator can be rebuilt from an identifier —
        # without this a queued job resumes with no link and cannot be fetched
        "UPDATE jobs SET url = 'https://www.youtube.com/watch?v=' || substr(source_ref, 9)"
        " WHERE url = '' AND source_ref LIKE 'youtube:%'",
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


def insert_job(connection: sqlite3.Connection, source_ref: str, url: str,
               title: str, artist: str, album: str) -> dict[str, Any]:
    cursor = connection.execute(
        "INSERT INTO jobs (source_ref, url, title, artist, album) VALUES (?, ?, ?, ?, ?)",
        (source_ref, url, title, artist, album),
    )
    row = connection.execute("SELECT * FROM jobs WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def insert_track(
    connection: sqlite3.Connection, source_ref: str, title: str, artist: str, album: str, path: str = ""
) -> dict[str, Any]:
    cursor = connection.execute(
        "INSERT INTO tracks (source_ref, title, artist, album, path) VALUES (?, ?, ?, ?, ?)",
        (source_ref, title, artist, album, path),
    )
    row = connection.execute("SELECT * FROM tracks WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def list_jobs(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute("SELECT * FROM jobs ORDER BY id").fetchall()
    return [dict(row) for row in rows]


def list_tracks(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute("SELECT * FROM tracks ORDER BY id").fetchall()
    return [dict(row) for row in rows]


def find_track(connection: sqlite3.Connection, source_ref: str) -> dict[str, Any] | None:
    row = connection.execute("SELECT * FROM tracks WHERE source_ref = ?", (source_ref,)).fetchone()
    return dict(row) if row else None


def find_active_job(connection: sqlite3.Connection, source_ref: str) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT * FROM jobs WHERE source_ref = ? AND status IN ('queued', 'running')",
        (source_ref,),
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


def get_setting(connection: sqlite3.Connection, key: str) -> str | None:
    row = connection.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_setting(connection: sqlite3.Connection, key: str, value: str) -> None:
    connection.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def get_stt_evidence(connection: sqlite3.Connection, source_ref: str, audio_sha256: str) -> list[dict[str, Any]] | None:
    row = connection.execute(
        "SELECT observations FROM stt_evidence WHERE source_ref = ? AND audio_sha256 = ?",
        (source_ref, audio_sha256),
    ).fetchone()
    if row is None:
        return None
    observations: list[dict[str, Any]] = json.loads(row["observations"])
    return observations


def put_stt_evidence(connection: sqlite3.Connection, source_ref: str, audio_sha256: str,
                     model: str | None, observations: list[dict[str, Any]]) -> None:
    connection.execute(
        "INSERT OR REPLACE INTO stt_evidence (source_ref, audio_sha256, model, observations) VALUES (?, ?, ?, ?)",
        (source_ref, audio_sha256, model, json.dumps(observations, ensure_ascii=False)),
    )


def delete_track(connection: sqlite3.Connection, track_id: int) -> None:
    connection.execute("DELETE FROM lyrics_candidates WHERE track_id = ?", (track_id,))
    connection.execute("DELETE FROM tracks WHERE id = ?", (track_id,))


def add_lyrics_candidate(connection: sqlite3.Connection, track_id: int,
                         candidate: dict[str, Any]) -> int:
    cursor = connection.execute(
        """INSERT INTO lyrics_candidates
           (track_id, source_type, source_id, synchronized, original_text, display_text, converted)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (track_id, candidate["source_type"], candidate["source_id"],
         int(candidate["synchronized"]), candidate["original_text"],
         candidate["display_text"], int(candidate["converted"])),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("insert returned no rowid")
    return int(cursor.lastrowid)


def replace_lyrics_candidates(connection: sqlite3.Connection, track_id: int,
                              candidates: list[dict[str, Any]]) -> list[int]:
    connection.execute("DELETE FROM lyrics_candidates WHERE track_id = ?", (track_id,))
    return [add_lyrics_candidate(connection, track_id, candidate) for candidate in candidates]


def update_lyrics_candidate(connection: sqlite3.Connection, candidate_id: int, **fields: Any) -> None:
    _update(connection, "lyrics_candidates", candidate_id, fields)


def list_lyrics_candidates(connection: sqlite3.Connection, track_id: int) -> list[dict[str, Any]]:
    rows = connection.execute(
        "SELECT * FROM lyrics_candidates WHERE track_id = ? ORDER BY id", (track_id,)
    ).fetchall()
    return [
        dict(row) | {
            "synchronized": bool(row["synchronized"]),
            "converted": bool(row["converted"]),
            "preview_anchors": json.loads(row["preview_anchors"]) if row["preview_anchors"] else [],
        }
        for row in rows
    ]


def mark_running_jobs_interrupted(connection: sqlite3.Connection) -> None:
    connection.execute(
        "UPDATE jobs SET status = 'interrupted', stage = NULL WHERE status = 'running'"
    )
