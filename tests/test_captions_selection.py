from songhub.source import pick_caption_track

# recorded shape of yt-dlp's `subtitles` mapping (creator captions only —
# fetch_captions never passes `automatic_captions`)
SUBTITLES = {
    "en": [{"ext": "vtt", "url": "https://example.invalid/en.vtt"}],
    "zh": [
        {"ext": "srv3", "url": "https://example.invalid/zh.srv3"},
        {"ext": "vtt", "url": "https://example.invalid/zh.vtt"},
    ],
    "yue": [{"ext": "srv3", "url": "https://example.invalid/yue.srv3"}],
}


def test_cantonese_wins_over_generic_chinese_and_english():
    language, chosen = pick_caption_track(SUBTITLES)
    assert language == "yue"
    assert chosen["url"].endswith("yue.srv3")  # only format available for yue


def test_vtt_is_preferred_within_a_language():
    language, chosen = pick_caption_track({"zh": SUBTITLES["zh"]})
    assert language == "zh"
    assert chosen["ext"] == "vtt"


def test_no_supported_language_yields_none():
    assert pick_caption_track({"en": SUBTITLES["en"]}) is None
    assert pick_caption_track({}) is None
