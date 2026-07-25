from fastapi.testclient import TestClient

from songhub.app import Config, create_app
from songhub.source import SourceThrottled, classify_download_error
from tests.conftest import confirm
from tests.fake_session import FakeSessionCapturer
from tests.fake_source import FakeSourceProvider


def test_bot_check_and_unavailable_are_classified_differently():
    assert classify_download_error("ERROR: [youtube] abc: Sign in to confirm you’re not a bot. Use --cookies…") == "throttled"
    assert classify_download_error("ERROR: [youtube] abc: Video unavailable") == "gone"
    assert classify_download_error("ERROR: [youtube] abc: Private video. Sign in if you've been granted access") == "gone"


class ThrottledProvider(FakeSourceProvider):
    def search(self, query):
        raise SourceThrottled(query)

    def video_info(self, source_ref):
        raise SourceThrottled(source_ref)


def throttled_client(tmp_path, capturer=None):
    config = Config(
        data_dir=tmp_path / "home",
        source_provider=ThrottledProvider(),
        # never let a test reach the real capturer and start a browser (#25)
        session_capturer=capturer or FakeSessionCapturer(),
    )
    return TestClient(create_app(config), base_url="http://127.0.0.1")


def test_pasted_url_during_throttling_reports_try_later(tmp_path):
    with throttled_client(tmp_path) as client:
        response = client.get("/api/search", params={"q": "https://youtu.be/dQw4w9WgXcQ"})
        assert response.status_code == 503
        assert "稍後再試" in response.json()["detail"]


def test_text_search_during_throttling_reports_try_later(tmp_path):
    with throttled_client(tmp_path) as client:
        response = client.get("/api/search", params={"q": "喜帖街"})
        assert response.status_code == 503
        assert "稍後再試" in response.json()["detail"]


def test_confirm_during_throttling_still_queues_the_job(tmp_path, ffmpeg_present):
    with throttled_client(tmp_path) as client:
        response = confirm(client)
        assert response.status_code == 201
        assert response.json()["job"]["status"] == "queued"
