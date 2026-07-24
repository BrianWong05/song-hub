from songhub.normalize import comparison_form, is_non_lyric_cue


def test_simplified_and_traditional_share_a_comparison_form():
    assert comparison_form("广东歌") == comparison_form("廣東歌")


def test_punctuation_and_width_are_normalized_away():
    assert comparison_form("喜帖街，好嗎？！") == comparison_form("喜帖街好嗎")
    assert comparison_form("ＨＥＬＬＯ Ｗｏｒｌｄ") == comparison_form("hello world")


def test_bracketed_annotations_are_removed():
    assert comparison_form("喜帖街【副歌】") == comparison_form("喜帖街")
    assert comparison_form("喜帖街 (合唱)") == comparison_form("喜帖街")


def test_comparison_form_keeps_repeated_content_distinct_lines():
    # normalization applies per line; identical chorus lines stay identical, not deduped
    lines = ["終須會時辰到", "終須會時辰到"]
    assert [comparison_form(line) for line in lines] == [comparison_form("終須會時辰到")] * 2


def test_non_lyric_cues_are_identified():
    assert is_non_lyric_cue("[掌聲]")
    assert is_non_lyric_cue("（音樂）")
    assert is_non_lyric_cue("♪")
    assert is_non_lyric_cue("[Applause]")
    assert is_non_lyric_cue("對白：你好")
    assert not is_non_lyric_cue("喜帖街")
    assert not is_non_lyric_cue("終須會時辰到別怕")
