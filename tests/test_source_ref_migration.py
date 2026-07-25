"""#28, #29 — a Library collected before these changes survives them."""

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from songhub import db
from songhub.app import create_app
from songhub.speech import file_sha256, gather_evidence

# the schema as it stood before Source References existed; migrations are
# append-only, so slicing the historical list still builds the old shape
PRE_SOURCE_REF_VERSION = 9

TRACK_PATH = "library/謝安琪/謝安琪 - 喜帖街.mp3"
TRACK_REF = "youtube:dQw4w9WgXcQ"
JOB_REF = "youtube:AAAAAAAAAAA"
OBSERVATIONS = [{"start": 1.5, "end": 3.0, "text": "喜帖街"}]


def seed_pre_change_db(path, audio_sha="0" * 64):
    """A database at the shape that predates this ticket, with one of everything."""
    with db.connect(path) as connection:
        connection.execute("CREATE TABLE schema_version (version INTEGER NOT NULL)")
        for statements in db.MIGRATIONS[:PRE_SOURCE_REF_VERSION]:
            for statement in statements:
                connection.execute(statement)
        connection.execute(
            "INSERT INTO schema_version (version) VALUES (?)", (PRE_SOURCE_REF_VERSION,)
        )
        connection.execute(
            "INSERT INTO tracks (video_id, title, artist, album, path, lyrics_status)"
            " VALUES ('dQw4w9WgXcQ', '喜帖街', '謝安琪', '', ?, 'needs_review')",
            (TRACK_PATH,),
        )
        connection.execute(
            "INSERT INTO lyrics_candidates"
            " (track_id, source_type, source_id, synchronized, original_text, display_text, converted)"
            " VALUES (1, 'lrclib', '12345', 1, '[00:01.50]喜帖街', '[00:01.50]喜帖街', 0)"
        )
        connection.execute(
            "INSERT INTO jobs (video_id, title, artist, album, status)"
            " VALUES ('AAAAAAAAAAA', '囍帖街', '謝安琪', '', 'queued')"
        )
        connection.execute(
            "INSERT INTO stt_evidence (video_id, audio_sha256, model, observations)"
            " VALUES ('dQw4w9WgXcQ', ?, 'sense-voice-small', ?)",
            (audio_sha, json.dumps(OBSERVATIONS)),
        )
    return path


@pytest.fixture
def migrated_db(tmp_path):
    path = seed_pre_change_db(tmp_path / "songhub.db")
    db.init_db(path)
    return path


def test_library_tracks_survive_with_a_namespaced_source_ref(migrated_db):
    with db.connect(migrated_db) as connection:
        track = db.find_track(connection, TRACK_REF)
        assert track is not None
        assert track["title"] == "喜帖街"
        assert track["path"] == TRACK_PATH, "the file on disk must not be disturbed"
        assert track["lyrics_status"] == "needs_review"
        candidates = db.list_lyrics_candidates(connection, track["id"])
    assert [candidate["source_id"] for candidate in candidates] == ["12345"]
    assert candidates[0]["display_text"] == "[00:01.50]喜帖街"


def test_queued_download_jobs_survive_with_a_namespaced_source_ref(migrated_db):
    with db.connect(migrated_db) as connection:
        assert db.find_active_job(connection, JOB_REF) is not None


def test_a_job_queued_before_locators_existed_still_knows_where_to_fetch_from(migrated_db):
    """#29 gave Download Jobs a url. A job queued before that would otherwise
    resume with an empty link and fail as an unsupported source."""
    with db.connect(migrated_db) as connection:
        job = db.find_active_job(connection, JOB_REF)
    assert job["url"] == "https://www.youtube.com/watch?v=AAAAAAAAAAA"


def test_source_ref_stays_unique_after_migrating(migrated_db):
    """Uniqueness has to survive the RENAME, not merely exist on a fresh schema."""
    with db.connect(migrated_db) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            db.insert_track(connection, TRACK_REF, "喜帖街", "謝安琪", "")


class ExplodingAligner:
    """Any call means the cached evidence was missed and STT would re-run."""

    model = "must-not-run"

    def analyze(self, wav, timeout):
        raise AssertionError("cached speech evidence was not reused")


def test_cached_speech_evidence_still_hits_instead_of_re_running_stt(tmp_path):
    audio = tmp_path / "clip.mp3"
    audio.write_bytes(b"not really an mp3, but it hashes")
    path = seed_pre_change_db(tmp_path / "songhub.db", audio_sha=file_sha256(audio))

    db.init_db(path)

    assert gather_evidence(path, TRACK_REF, audio, ExplodingAligner()) == OBSERVATIONS


def test_a_migrated_track_is_still_recognised_as_already_collected(config):
    """The dedupe promise across the migration, at the HTTP seam."""
    config.library_dir.mkdir(parents=True, exist_ok=True)
    mp3 = config.data_dir / TRACK_PATH
    mp3.parent.mkdir(parents=True, exist_ok=True)
    mp3.write_bytes(b"collected before this ticket")
    seed_pre_change_db(config.db_path)

    with TestClient(create_app(config), base_url="http://127.0.0.1") as client:
        tracks = client.get("/api/tracks").json()["tracks"]
        assert [track["source_ref"] for track in tracks] == [TRACK_REF]
        assert mp3.read_bytes() == b"collected before this ticket"

        results = client.get(
            "/api/search", params={"q": "https://youtu.be/dQw4w9WgXcQ"}
        ).json()["results"]
        assert results[0]["in_library_track_id"] == tracks[0]["id"]
