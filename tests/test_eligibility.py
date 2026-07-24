import pytest

from tests.fake_source import make_result

INELIGIBLE_CASES = [
    ([make_result(availability="private")], "私人影片"),
    ([make_result(availability="needs_auth")], "需要登入"),
    ([make_result(availability="subscriber_only")], "會員限定"),
    ([make_result(availability="premium_only")], "付費影片"),
    ([make_result(age_restricted=True)], "年齡限制"),
    ([make_result(live_status="is_live")], "直播"),
    ([make_result(live_status="is_upcoming")], "直播或首播"),
]


@pytest.mark.parametrize("source,expected_reason", INELIGIBLE_CASES, indirect=["source"])
def test_out_of_scope_videos_are_ineligible_with_reason(client, expected_reason):
    result = client.get("/api/search", params={"q": "喜帖街"}).json()["results"][0]
    assert result["eligible"] is False
    assert expected_reason in result["ineligible_reason"]
    assert "不在支援範圍" in result["ineligible_reason"] or "錄音" in result["ineligible_reason"]


@pytest.mark.parametrize("source", [[make_result(duration_seconds=45 * 60)]], indirect=True)
def test_long_video_warns_but_stays_eligible(client):
    result = client.get("/api/search", params={"q": "演唱會"}).json()["results"][0]
    assert result["eligible"] is True
    assert result["long_video_warning"] is True


def test_normal_video_has_no_long_warning(client):
    result = client.get("/api/search", params={"q": "喜帖街"}).json()["results"][0]
    assert result["long_video_warning"] is False


@pytest.mark.parametrize("source", [[make_result(live_status="is_live")]], indirect=True)
def test_confirming_an_ineligible_video_is_refused_server_side(client, ffmpeg_present):
    from tests.test_jobs import confirm

    response = confirm(client)
    assert response.status_code == 422
    assert "直播" in response.json()["detail"]


@pytest.mark.parametrize("source", [[]], indirect=True)
def test_confirming_a_vanished_video_reports_source_gone(client, ffmpeg_present):
    from tests.test_jobs import confirm

    response = confirm(client)
    assert response.status_code == 404
