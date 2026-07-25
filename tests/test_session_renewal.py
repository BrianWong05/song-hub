import time

import pytest

from songhub.source import SourceThrottled, YtDlpProvider
from tests.conftest import confirm, start_worker_client, wait_for_job
from tests.fake_source import FakeSourceProvider
from tests.test_youtube_session import HEADERS, wait_for_session


class BotCheckedProvider(FakeSourceProvider):
    """YouTube refuses the download until the YouTube Session is renewed."""

    def __init__(self, capturer, **kwargs):
        super().__init__(**kwargs)
        self.capturer = capturer

    def fetch_audio(self, source_ref, dest_dir, on_progress):
        if not self.capturer.headless_calls:
            raise SourceThrottled("Sign in to confirm you're not a bot")
        return super().fetch_audio(source_ref, dest_dir, on_progress)


class AlwaysBotChecked(FakeSourceProvider):
    def fetch_audio(self, source_ref, dest_dir, on_progress):
        raise SourceThrottled("Sign in to confirm you're not a bot")


def sign_in(client):
    client.post("/api/youtube/signin", headers=HEADERS)
    assert wait_for_session(client)["signed_in"] is True


# --- the provider reads the captured session ---------------------------------


def test_provider_omits_cookiefile_when_signed_out():
    assert "cookiefile" not in YtDlpProvider()._options()


def test_provider_passes_the_captured_session():
    provider = YtDlpProvider(cookiefile=lambda: "/data/cookies.txt")
    assert provider._options()["cookiefile"] == "/data/cookies.txt"


def test_provider_reads_the_session_per_call():
    current = {"path": None}
    provider = YtDlpProvider(cookiefile=lambda: current["path"])
    assert "cookiefile" not in provider._options()
    current["path"] = "/data/cookies.txt"  # signed in at runtime, no restart
    assert provider._options()["cookiefile"] == "/data/cookies.txt"


def test_the_app_wires_the_captured_session_into_yt_dlp(client, config, capturer):
    from songhub.session import YoutubeSession

    session = YoutubeSession(config.data_dir, capturer)
    assert session.cookiefile is None
    sign_in(client)
    assert session.cookiefile == str(config.data_dir / "cookies.txt")


# --- renewal on a bot check --------------------------------------------------


def test_a_bot_check_renews_the_session_and_retries(config, capturer, fixture_audio, fixture_thumb):
    config.source_provider = BotCheckedProvider(
        capturer, audio_file=fixture_audio, thumb_bytes=fixture_thumb)
    with start_worker_client(config) as client:
        sign_in(client)
        job_id = confirm(client).json()["job"]["id"]
        job = wait_for_job(client, job_id)
    assert job["status"] == "done"
    assert len(capturer.headless_calls) == 1, "exactly one silent renewal"


def test_renewal_is_attempted_once_per_job(config, capturer, fixture_audio, fixture_thumb):
    config.source_provider = AlwaysBotChecked(
        audio_file=fixture_audio, thumb_bytes=fixture_thumb)
    with start_worker_client(config) as client:
        sign_in(client)
        job_id = confirm(client).json()["job"]["id"]
        job = wait_for_job(client, job_id)
    assert job["status"] == "failed"
    # two backoffs are configured, so the job retried — renewal still ran once
    assert len(capturer.headless_calls) == 1


@pytest.mark.parametrize("capturer", [{"succeeds": False}], indirect=True)
def test_a_signed_out_app_never_launches_chrome_on_a_bot_check(
    config, capturer, fixture_audio, fixture_thumb,
):
    config.source_provider = AlwaysBotChecked(
        audio_file=fixture_audio, thumb_bytes=fixture_thumb)
    with start_worker_client(config) as client:
        job_id = confirm(client).json()["job"]["id"]
        assert wait_for_job(client, job_id)["status"] == "failed"
    assert capturer.calls == [], "nothing to renew when signed out"


def test_a_signed_out_bot_check_asks_the_operator_to_sign_in(
    config, capturer, fixture_audio, fixture_thumb,
):
    config.source_provider = AlwaysBotChecked(
        audio_file=fixture_audio, thumb_bytes=fixture_thumb)
    with start_worker_client(config) as client:
        job_id = confirm(client).json()["job"]["id"]
        job = wait_for_job(client, job_id)
    # inviting a retry would be a lie — only signing in can help
    assert "登入 YouTube" in job["detail"]


def test_a_network_failure_still_reports_a_network_failure(
    config, capturer, fixture_audio, fixture_thumb,
):
    provider = FakeSourceProvider(audio_file=fixture_audio, thumb_bytes=fixture_thumb)
    provider.fetch_error = OSError("connection reset")
    config.source_provider = provider
    with start_worker_client(config) as client:
        job_id = confirm(client).json()["job"]["id"]
        job = wait_for_job(client, job_id)
    assert "登入" not in job["detail"], "a network fault must not be blamed on the session"


def test_a_rate_limit_is_not_blamed_on_the_session(
    config, capturer, fixture_audio, fixture_thumb,
):
    """SourceThrottled also covers rate limits, which signing in cannot fix."""
    provider = FakeSourceProvider(audio_file=fixture_audio, thumb_bytes=fixture_thumb)
    provider.fetch_error = SourceThrottled("HTTP Error 429: Too Many Requests")
    config.source_provider = provider
    with start_worker_client(config) as client:
        sign_in(client)
        job_id = confirm(client).json()["job"]["id"]
        job = wait_for_job(client, job_id)
    assert "登入" not in job["detail"]
    assert capturer.headless_calls == [], "a rate limit must not launch Chrome"


def test_a_failed_renewal_asks_the_operator_to_sign_in(
    config, capturer, fixture_audio, fixture_thumb,
):
    config.source_provider = AlwaysBotChecked(
        audio_file=fixture_audio, thumb_bytes=fixture_thumb)
    with start_worker_client(config) as client:
        sign_in(client)
        capturer.succeeds = False  # the retained profile no longer holds a session
        job_id = confirm(client).json()["job"]["id"]
        assert wait_for_job(client, job_id)["status"] == "failed"
        session = client.get("/api/youtube/session").json()
    assert session["status"] == "failed"
    assert session["signed_in"] is False
    assert "重新登入" in session["detail"]


def test_a_bot_check_during_search_renews_without_blocking_the_search(client, capturer, config):
    from songhub.source import SourceThrottled

    sign_in(client)
    config.source_provider.search = lambda query: (_ for _ in ()).throw(
        SourceThrottled("Sign in to confirm you're not a bot"))
    assert client.get("/api/search", params={"q": "喜帖街"}).status_code == 503
    for _ in range(100):  # renewal is fired in the background, not awaited
        if capturer.headless_calls:
            break
        time.sleep(0.01)
    assert capturer.headless_calls, "a bot check during search must refresh the session"


def test_an_ordinary_network_failure_does_not_renew(
    config, capturer, fixture_audio, fixture_thumb,
):
    provider = FakeSourceProvider(audio_file=fixture_audio, thumb_bytes=fixture_thumb)
    provider.fetch_error = OSError("connection reset")
    config.source_provider = provider
    with start_worker_client(config) as client:
        sign_in(client)
        job_id = confirm(client).json()["job"]["id"]
        assert wait_for_job(client, job_id)["status"] == "failed"
    assert capturer.headless_calls == [], "only a bot check justifies a renewal"
