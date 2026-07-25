from songhub import db
from songhub.speech import gather_evidence

OBSERVATIONS = [{"start": 1.0, "end": 2.0, "text": "測試"}]


class CountingAligner:
    status = "ready"
    model = "fake-stt"

    def __init__(self, result=OBSERVATIONS):
        self.result = result
        self.calls = 0

    def analyze(self, wav, timeout=60.0):
        self.calls += 1
        return self.result


def setup_db(config):
    config.data_dir.mkdir(parents=True, exist_ok=True)
    db.init_db(config.db_path)


def test_cache_hit_skips_inference(config, fixture_audio):
    setup_db(config)
    aligner = CountingAligner()
    first = gather_evidence(config.db_path, "youtube:dQw4w9WgXcQ", fixture_audio, aligner)
    second = gather_evidence(config.db_path, "youtube:dQw4w9WgXcQ", fixture_audio, aligner)
    assert first == second == OBSERVATIONS
    assert aligner.calls == 1


def test_different_audio_bytes_reanalyze(config, fixture_audio, tmp_path):
    setup_db(config)
    aligner = CountingAligner()
    gather_evidence(config.db_path, "youtube:dQw4w9WgXcQ", fixture_audio, aligner)
    other = tmp_path / "other.m4a"
    other.write_bytes(fixture_audio.read_bytes() + b"\x00")
    gather_evidence(config.db_path, "youtube:dQw4w9WgXcQ", other, aligner)
    assert aligner.calls == 2


def test_failed_analysis_is_not_cached(config, fixture_audio):
    setup_db(config)
    failing = CountingAligner(result=None)
    assert gather_evidence(config.db_path, "youtube:dQw4w9WgXcQ", fixture_audio, failing) is None
    assert gather_evidence(config.db_path, "youtube:dQw4w9WgXcQ", fixture_audio, failing) is None
    assert failing.calls == 2  # nothing cached, retried next time
