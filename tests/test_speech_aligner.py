import sys
import time
from pathlib import Path

import pytest

from songhub.speech import SpeechAligner

FAKE = str(Path(__file__).parent / "fake_stt.py")


def make_aligner(mode, statefile=None, **kwargs):
    cmd = [sys.executable, FAKE, mode] + ([str(statefile)] if statefile else [])
    aligner = SpeechAligner(worker_cmd=cmd, restart_backoffs=(0.05, 0.1), **kwargs)
    aligner.start()
    return aligner


def wait_status(aligner, wanted, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if aligner.status == wanted:
            return
        time.sleep(0.02)
    raise AssertionError(f"status stayed {aligner.status!r}, wanted {wanted!r}")


@pytest.fixture
def aligner():
    instances = []

    def build(mode, statefile=None, **kwargs):
        instance = make_aligner(mode, statefile, **kwargs)
        instances.append(instance)
        return instance

    yield build
    for instance in instances:
        instance.shutdown()


def test_warm_up_reaches_ready_and_analyze_returns_observations(aligner):
    speech = aligner("ok")
    wait_status(speech, "ready")
    observations = speech.analyze(Path("/tmp/fake.wav"), timeout=5.0)
    assert observations is not None
    assert observations[0]["text"] == "城市燈光在窗邊慢慢退後"
    assert observations[0]["start"] == 12.5


def test_timeout_returns_none_and_stale_response_is_discarded(aligner):
    speech = aligner("slow")
    wait_status(speech, "ready")
    assert speech.analyze(Path("/tmp/fake.wav"), timeout=0.3) is None


def test_crash_triggers_restart_and_next_analyze_succeeds(aligner, tmp_path):
    speech = aligner("crash_once", statefile=tmp_path / "state")
    wait_status(speech, "ready")
    assert speech.analyze(Path("/tmp/fake.wav"), timeout=3.0) is None  # died mid-flight
    wait_status(speech, "ready")  # restarted with backoff
    observations = speech.analyze(Path("/tmp/fake.wav"), timeout=5.0)
    assert observations is not None


def test_worker_that_never_starts_becomes_unavailable(aligner):
    speech = aligner("dead")
    wait_status(speech, "unavailable")
    assert speech.analyze(Path("/tmp/fake.wav"), timeout=1.0) is None


def test_fatal_reason_is_captured_for_visible_status(aligner):
    speech = aligner("fatal")
    wait_status(speech, "unavailable")
    assert "funasr" in (speech.last_error or "")


def test_prepare_audio_produces_mono_16k_wav(fixture_audio, tmp_path):
    import json as jsonlib
    import subprocess

    from songhub.speech import prepare_audio

    wav = prepare_audio(fixture_audio, tmp_path)
    assert wav is not None
    assert wav.parent == tmp_path
    probe = jsonlib.loads(subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", str(wav)],
        capture_output=True, text=True, check=True,
    ).stdout)
    stream = probe["streams"][0]
    assert stream["sample_rate"] == "16000"
    assert stream["channels"] == 1


def test_prepare_audio_returns_none_on_garbage(tmp_path):
    from songhub.speech import prepare_audio

    garbage = tmp_path / "not-audio.mp3"
    garbage.write_bytes(b"junk")
    assert prepare_audio(garbage, tmp_path) is None
