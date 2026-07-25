import pytest

from tests.fake_source import make_result

CASES = [
    (
        make_result(title="謝安琪《喜帖街》Official MV【HD】", channel="謝安琪 - Topic"),
        {"title": "喜帖街", "artist": "謝安琪"},
    ),
    (
        make_result(title="Eason Chan - 富士山下 (Official Audio)", channel="EasonChannel"),
        {"title": "富士山下", "artist": "Eason Chan"},
    ),
    (
        make_result(title="大哥 [Official MV]", channel="衛蘭 Janice - Topic"),
        {"title": "大哥", "artist": "衛蘭 Janice"},
    ),
    (
        make_result(title="好風景", channel="小明台"),
        {"title": "好風景", "artist": "小明台"},
    ),
]


@pytest.mark.parametrize("source,expected", [([case], expected) for case, expected in CASES], indirect=["source"])
def test_prefill_strips_junk_and_derives_artist(client, expected):
    result = client.get("/api/search", params={"q": "任何"}).json()["results"][0]
    assert result["prefill"] == expected
