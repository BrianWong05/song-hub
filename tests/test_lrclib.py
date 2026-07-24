import json

import pytest

from songhub.lrclib import LrclibClient, LrclibUnavailable

# recorded response shapes per https://lrclib.net/docs (from the #4 research)
GET_RESPONSE = {
    "id": 3396226,
    "trackName": "喜帖街",
    "artistName": "謝安琪",
    "albumName": "Binary",
    "duration": 233,
    "instrumental": False,
    "plainLyrics": "城市燈光在窗邊慢慢退後",
    "syncedLyrics": "[00:52.10]城市燈光在窗邊慢慢退後",
}
SEARCH_RESPONSE = [GET_RESPONSE | {"id": 999, "albumName": ""}]


class Transport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, url, params, timeout):
        self.requests.append((url, params))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def test_exact_get_sends_canonical_fields_and_duration():
    transport = Transport([(200, {}, json.dumps(GET_RESPONSE))])
    client = LrclibClient(http_get=transport)
    record = client.get_exact("謝安琪", "喜帖街", "Binary", 233)
    assert record is not None
    assert record.synced_lyrics.startswith("[00:52.10]")
    url, params = transport.requests[0]
    assert url.endswith("/api/get")
    assert params == {"artist_name": "謝安琪", "track_name": "喜帖街", "album_name": "Binary", "duration": "233"}


def test_exact_get_returns_none_on_404():
    client = LrclibClient(http_get=Transport([(404, {}, "")]))
    assert client.get_exact("謝安琪", "喜帖街", "", 233) is None


def test_search_returns_candidate_records():
    transport = Transport([(200, {}, json.dumps(SEARCH_RESPONSE))])
    client = LrclibClient(http_get=transport)
    records = client.search("謝安琪", "喜帖街")
    assert [record.id for record in records] == [999]
    assert transport.requests[0][0].endswith("/api/search")


def test_429_honors_retry_after_then_retries_once():
    slept = []
    transport = Transport([
        (429, {"Retry-After": "7"}, ""),
        (200, {}, json.dumps(GET_RESPONSE)),
    ])
    client = LrclibClient(http_get=transport, sleep=slept.append)
    record = client.get_exact("謝安琪", "喜帖街", "", 233)
    assert record is not None
    assert slept == [7.0]
    assert len(transport.requests) == 2


def test_http_date_retry_after_falls_back_to_default_delay():
    slept = []
    transport = Transport([
        (429, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}, ""),
        (200, {}, json.dumps(GET_RESPONSE)),
    ])
    client = LrclibClient(http_get=transport, sleep=slept.append)
    assert client.get_exact("謝安琪", "喜帖街", "", 233) is not None
    assert slept == [5.0]


def test_second_429_gives_up_as_unavailable():
    client = LrclibClient(http_get=Transport([(429, {"Retry-After": "1"}, ""), (429, {}, "")]), sleep=lambda _: None)
    with pytest.raises(LrclibUnavailable):
        client.get_exact("謝安琪", "喜帖街", "", 233)


def test_transport_errors_become_unavailable():
    client = LrclibClient(http_get=Transport([TimeoutError("slow")]))
    with pytest.raises(LrclibUnavailable):
        client.search("謝安琪", "喜帖街")
