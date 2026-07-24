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
