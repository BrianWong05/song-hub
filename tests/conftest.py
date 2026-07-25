import stat
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from songhub.app import Config, create_app
from tests.fake_source import FakeSourceProvider


@pytest.fixture(scope="session")
def fixture_audio(tmp_path_factory):
    path = tmp_path_factory.mktemp("media") / "clip.m4a"
    subprocess.run(
        ["ffmpeg", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:a", "aac", str(path)],
        check=True, capture_output=True,
    )
    return path


@pytest.fixture(scope="session")
def fixture_thumb(tmp_path_factory):
    path = tmp_path_factory.mktemp("media") / "thumb.jpg"
    subprocess.run(
        ["ffmpeg", "-f", "lavfi", "-i", "color=c=red:s=1280x720", "-frames:v", "1", str(path)],
        check=True, capture_output=True,
    )
    return path.read_bytes()


@pytest.fixture
def source(request, fixture_audio, fixture_thumb):
    return FakeSourceProvider(getattr(request, "param", None), audio_file=fixture_audio, thumb_bytes=fixture_thumb)


class OfflineCatalog:
    """Default lyrics catalog for tests: finds nothing, touches no network."""

    def get_exact(self, artist, title, album, duration):
        return None

    def search(self, artist, title):
        return []


@pytest.fixture
def volumes():
    from tests.fake_volumes import FakeVolumeGateway

    return FakeVolumeGateway()


@pytest.fixture
def capturer(request):
    """Stands in for Chrome — no test ever launches a browser (#25)."""
    from tests.fake_session import FakeSessionCapturer

    return FakeSessionCapturer(**(getattr(request, "param", None) or {}))


@pytest.fixture
def config(tmp_path, source, volumes, capturer):
    return Config(
        data_dir=tmp_path / "home",
        source_provider=source,
        retry_backoff_seconds=(0.01, 0.01),
        start_worker=False,
        lyrics_catalog=OfflineCatalog(),
        stt_enabled=False,
        stt_timeout=3.0,
        stt_restart_backoffs=(0.05, 0.1),
        volume_gateway=volumes,
        session_capturer=capturer,
    )


def start_worker_client(config):
    """A TestClient over a fresh app instance with the worker running."""
    config.start_worker = True
    return TestClient(create_app(config), base_url="http://127.0.0.1")


@pytest.fixture
def worker_client(config):
    with start_worker_client(config) as client:
        yield client


def wait_for_job(client, job_id, timeout=30.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        jobs = {job["id"]: job for job in client.get("/api/jobs").json()["jobs"]}
        job = jobs[job_id]
        if job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} still {job['status']} after {timeout}s")


@pytest.fixture
def client(config):
    with TestClient(create_app(config), base_url="http://127.0.0.1") as client:
        yield client


def install_fake_tool(directory, name, version_line):
    path = directory / name
    path.write_text(f'#!/bin/sh\necho "{version_line}"\n')
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def ffmpeg_present(tmp_path, monkeypatch):
    bindir = tmp_path / "fake-bin"
    bindir.mkdir()
    install_fake_tool(bindir, "ffmpeg", "ffmpeg version 7.1-test")
    install_fake_tool(bindir, "ffprobe", "ffprobe version 7.1-test")
    monkeypatch.setenv("PATH", str(bindir))
    return bindir


@pytest.fixture
def ffmpeg_missing(tmp_path, monkeypatch):
    empty = tmp_path / "empty-path"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))


def confirm(client, **overrides):
    body = {
        "source_ref": "youtube:dQw4w9WgXcQ",
        "title": "喜帖街",
        "artist": "謝安琪",
        "album": "",
    } | overrides
    # a real client posts the identity and the locator it got back from search
    body.setdefault("url", f"https://www.youtube.com/watch?v={body['source_ref'].partition(':')[2]}")
    return client.post("/api/jobs", json=body, headers={"X-SongHub": "1"})


def seed_track(config, source_ref="youtube:dQw4w9WgXcQ", title="喜帖街", artist="謝安琪"):
    from songhub import db

    with db.connect(config.db_path) as connection:
        return db.insert_track(connection, source_ref, title, artist, "")
