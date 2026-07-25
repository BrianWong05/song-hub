"""#30 — a recording Song Hub cannot use fails in seconds, not after retries."""

import pytest
from yt_dlp.utils import DownloadError, ExtractorError, GeoRestrictedError

from songhub.source import (
    GeoRestricted,
    LoginRequired,
    SourceThrottled,
    ToolingOutdated,
    VideoNotFound,
    raise_for_download_error,
)
from tests.conftest import confirm, start_worker_client, wait_for_job

HEADERS = {"X-SongHub": "1"}

# what yt-dlp actually hands back, captured from it rather than imagined
GEO_MESSAGE = (
    "ERROR: [Geo] x: This video is not available from your location due to geo restriction\n"
    "This video is available in China.\n"
    "You might want to use a VPN or a proxy server (with --proxy) to workaround."
)
LOGIN_MESSAGE = (
    "ERROR: [QQMusic] x: This video is only available for registered users. "
    "Use --cookies-from-browser or --cookies for the authentication."
)
# yt-dlp appends that same hint to every reason a signed-in session *might*
# have helped with, so these two carry it as well and must not read as logins
PRIVATE_MESSAGE = (
    "ERROR: [youtube] x: Private video. Sign in if you've been granted access to this video. "
    "Use --cookies-from-browser or --cookies for the authentication."
)
BOT_CHECK_MESSAGE = (
    "ERROR: [youtube] x: Sign in to confirm you're not a bot. "
    "Use --cookies-from-browser or --cookies for the authentication."
)
MEMBERS_ONLY_MESSAGE = (
    "ERROR: [youtube] x: Join this channel to get access to members-only content. "
    "Use --cookies-from-browser or --cookies for the authentication."
)


def wrapped(message, inner=None):
    """A DownloadError shaped the way yt-dlp builds one."""
    return DownloadError(message, (type(inner), inner, None) if inner is not None else None)


def test_geo_restriction_is_recognised_from_yt_dlps_own_type():
    error = wrapped(GEO_MESSAGE, GeoRestrictedError("geo", countries=["CN"]))
    with pytest.raises(GeoRestricted):
        raise_for_download_error(error, "qqmusic:x")


def test_a_login_wall_is_recognised_from_yt_dlps_own_flag_hint():
    """yt-dlp has no type for this — raise_login_required is a plain
    ExtractorError — so the marker is the hint yt-dlp itself appends."""
    error = wrapped(LOGIN_MESSAGE, ExtractorError("login", expected=True))
    with pytest.raises(LoginRequired):
        raise_for_download_error(error, "qqmusic:x")


def test_a_deleted_recording_is_not_a_login_wall():
    """The hint is appended to a private video too. Read as a login wall it
    would send the user hunting for an account that would not have helped."""
    with pytest.raises(VideoNotFound):
        raise_for_download_error(wrapped(PRIVATE_MESSAGE), "youtube:x")


def test_a_members_only_recording_is_a_login_wall():
    with pytest.raises(LoginRequired):
        raise_for_download_error(wrapped(MEMBERS_ONLY_MESSAGE), "youtube:x")


def test_a_link_no_extractor_claims_is_refused_rather_than_retried():
    """The pasted link is pre-checked, but an extractor can hand off to a
    nested link nothing serves, and that arrives only as text."""
    from songhub.source import UnsupportedSource

    with pytest.raises(UnsupportedSource):
        raise_for_download_error(
            wrapped("ERROR: No suitable extractor found for URL https://example.com/x.mp4"), "x"
        )


def test_a_failure_yt_dlp_did_not_expect_reads_as_needing_an_update():
    """yt-dlp flags what it anticipates; anything else means the site moved."""
    error = wrapped("ERROR: [youtube] x: something broke", ExtractorError("boom", expected=False))
    with pytest.raises(ToolingOutdated):
        raise_for_download_error(error, "youtube:x")


def test_the_bot_check_is_not_a_login_wall():
    """It says 'use --cookies' too, but it is a rate limit dressed as an auth
    prompt: it clears on its own, so it must be tested first or every throttle
    would read as a permanent login wall and stop being retried."""
    error = wrapped(BOT_CHECK_MESSAGE, ExtractorError("bot", expected=True))
    with pytest.raises(SourceThrottled):
        raise_for_download_error(error, "youtube:x")


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("ERROR: [youtube] x: Video unavailable", VideoNotFound),
        (PRIVATE_MESSAGE, VideoNotFound),
        ("ERROR: [youtube] x: Unable to extract player response", ToolingOutdated),
        ("ERROR: [youtube] x: Connection reset by peer", SourceThrottled),
    ],
)
def test_the_existing_classifications_are_unchanged(message, expected):
    with pytest.raises(expected):
        raise_for_download_error(wrapped(message), "youtube:x")


REFUSALS = [
    (GeoRestricted("blocked in your region"), "地區"),
    (LoginRequired("needs an account"), "登入"),
]


@pytest.mark.parametrize(("error", "expected_reason"), REFUSALS)
def test_a_refused_recording_is_out_of_scope_and_never_retried(
    client, config, source, ffmpeg_present, error, expected_reason
):
    job_id = confirm(client).json()["job"]["id"]
    source.fetch_error = error
    with start_worker_client(config) as worker_client:
        job = wait_for_job(worker_client, job_id)
        assert job["status"] == "failed"
        assert job["category"] == "out_of_scope"
        assert job["attempts"] == 1, "a refusal must not burn a backoff retry"
        assert expected_reason in job["detail"]
        assert "重試" not in job["detail"] or "不會" in job["detail"]
        # the raw tool output stays available, and stays out of the headline
        assert str(error) in job["error_output"]
        assert str(error) not in job["detail"]
        assert worker_client.post(f"/api/jobs/{job_id}/retry", headers=HEADERS).status_code == 409


@pytest.mark.parametrize(("error", "expected_reason"), REFUSALS)
def test_a_refused_link_is_explained_at_search_rather_than_queued(
    client, source, error, expected_reason
):
    def refuse(url):
        raise error

    source.resolve_url = refuse
    response = client.get("/api/search", params={"q": "https://youtu.be/dQw4w9WgXcQ"})
    assert response.status_code == 400
    assert expected_reason in response.json()["detail"]
