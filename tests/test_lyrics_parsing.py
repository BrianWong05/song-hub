from songhub.lyrics import parse_lrc, parse_vtt

LRC = """[ti:喜帖街]
[ar:謝安琪]
[00:52.10]城市燈光在窗邊慢慢退後
[00:59.00]熟悉旋律陪我走過夜色
[01:06.50][03:10.00]每個路口都有新的選擇
"""

VTT = """WEBVTT
Kind: captions
Language: yue

00:00:52.100 --> 00:00:58.900
城市燈光在窗邊慢慢退後

00:00:59.000 --> 00:01:06.400
熟悉旋律<c.yellow>陪我走過夜色</c>

00:01:07.000 --> 00:01:09.000
[掌聲]
"""


def test_parse_lrc_extracts_timed_lines_and_skips_metadata():
    lines = parse_lrc(LRC)
    assert lines[0].time_seconds == 52.10
    assert lines[0].text == "城市燈光在窗邊慢慢退後"
    assert len(lines) == 4  # multi-timestamp line expands to two ordered entries
    assert lines[2].time_seconds == 66.5
    assert lines[3].time_seconds == 190.0
    assert lines[2].text == lines[3].text == "每個路口都有新的選擇"


def test_parse_lrc_orders_by_time():
    lines = parse_lrc(LRC)
    assert [line.time_seconds for line in lines] == sorted(line.time_seconds for line in lines)


def test_parse_vtt_extracts_start_times_and_strips_tags():
    lines = parse_vtt(VTT)
    assert lines[0].time_seconds == 52.1
    assert lines[0].text == "城市燈光在窗邊慢慢退後"
    assert lines[1].text == "熟悉旋律陪我走過夜色"
    assert lines[2].text == "[掌聲]"  # cue filtering is the resolver's job, not the parser's


def test_parsers_tolerate_junk():
    assert parse_lrc("not lrc at all") == []
    assert parse_vtt("WEBVTT\n\ngarbage without timing") == []


def test_format_lrc_applies_offset_and_metadata():
    from songhub.lyrics import LyricsLine, format_lrc

    lines = [LyricsLine(52.1, "城市燈光在窗邊慢慢退後"), LyricsLine(59.0, "熟悉旋律陪我走過夜色")]
    text = format_lrc(lines, offset=2.5, title="喜帖街", artist="謝安琪")
    assert text.splitlines()[0] == "[ti:喜帖街]"
    assert text.splitlines()[1] == "[ar:謝安琪]"
    assert "[00:54.60]城市燈光在窗邊慢慢退後" in text
    assert "[01:01.50]熟悉旋律陪我走過夜色" in text


def test_format_lrc_clamps_negative_times_to_zero():
    from songhub.lyrics import LyricsLine, format_lrc

    text = format_lrc([LyricsLine(1.0, "早了")], offset=-5.0, title="t", artist="a")
    assert "[00:00.00]早了" in text
