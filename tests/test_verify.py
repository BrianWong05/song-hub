from songhub.lyrics import LyricsLine
from songhub.verify import verify

LINE_TEXTS = [
    "城市燈光在窗邊慢慢退後",
    "熟悉旋律陪我走過夜色",
    "每個路口都有新的選擇",
    "回頭一看仍然記得最初",
    "明天的路正在遠方等候",
    "我把這首歌帶上旅程",
    "讓沿途風景替心情伴奏",
    "下一段故事慢慢開始",
    "終須會時辰到別怕",
    "請放下手裡那鎖匙好嗎",
]


def candidate_lines(start=10.0, gap=7.0):
    return [LyricsLine(start + index * gap, text) for index, text in enumerate(LINE_TEXTS)]


def observations_from(lines, offset=0.0, scale=1.0, keep=None, texts=None):
    observations = []
    for index, line in enumerate(lines):
        if keep is not None and index not in keep:
            continue
        start = scale * line.time_seconds + offset
        observations.append({
            "start": start,
            "end": start + 4.0,
            "text": texts[index] if texts else line.text,
        })
    return observations


def test_constant_offset_is_recovered_within_tolerance():
    lines = candidate_lines()
    verdict = verify(lines, observations_from(lines, offset=2.5))
    assert verdict.confidence == "high"
    assert abs(verdict.offset - 2.5) < 0.2
    assert abs(verdict.scale - 1.0) < 0.0025


def test_perfectly_aligned_candidate_verifies_with_near_zero_offset():
    lines = candidate_lines()
    verdict = verify(lines, observations_from(lines))
    assert verdict.confidence == "high"
    assert abs(verdict.offset) < 0.1


def test_stretched_timeline_is_rejected_as_drift():
    lines = candidate_lines()
    verdict = verify(lines, observations_from(lines, scale=1.08))
    assert verdict.confidence == "rejected"
    assert "不同版本" in verdict.reason


def test_shortened_recording_is_rejected_as_drift():
    lines = candidate_lines()
    verdict = verify(lines, observations_from(lines, scale=0.90))
    assert verdict.confidence == "rejected"


def test_correct_text_with_sparse_evidence_lands_needs_review():
    lines = candidate_lines()
    sparse = observations_from(lines, offset=1.0, keep={0, 4, 9})  # 3 anchors, wide span
    verdict = verify(lines, sparse)
    assert verdict.confidence == "medium"
    assert abs(verdict.offset - 1.0) < 0.3


def test_unrelated_text_is_rejected():
    lines = candidate_lines()
    unrelated = observations_from(lines, texts=[
        "完全不同的內容一", "亂數字句子二", "今天天氣很好三", "無關的歌詞四", "另一首歌五",
        "不是這首六", "隨便說話七", "毫無關聯八", "路人對話九", "背景雜音十",
    ])
    verdict = verify(lines, unrelated)
    assert verdict.confidence == "rejected"


def test_contradictory_residuals_never_verify_silently():
    lines = candidate_lines()
    observations = observations_from(lines, offset=1.0)
    for index in (2, 5, 8):  # scatter some anchors far off the fit line
        observations[index]["start"] += 4.0
    verdict = verify(lines, observations)
    assert verdict.confidence in ("medium", "rejected")  # anything but high


def test_growing_residuals_reject_as_live_style_drift():
    lines = candidate_lines()
    observations = observations_from(lines, offset=1.0)
    for index, observation in enumerate(observations):
        observation["start"] += index * 0.45 * (1 if index % 2 == 0 else -1)
    verdict = verify(lines, observations)
    assert verdict.confidence == "rejected"
    assert "累積" in verdict.reason or "不同版本" in verdict.reason


def test_interleaved_contradicting_transcript_never_verifies():
    lines = candidate_lines()
    observations = observations_from(lines, offset=1.0)
    junk = ["路人在說話", "跟歌詞無關", "廣告時間到", "完全不同內容", "背景人聲"]
    for index, text in enumerate(junk):
        base = observations[index * 2]["start"] + 2.0
        observations.append({"start": base, "end": base + 2.0, "text": text})
    verdict = verify(lines, observations)
    assert verdict.confidence != "high"  # unmatched speech is counter-evidence


def test_one_percent_scale_lands_medium_never_high():
    lines = candidate_lines()
    verdict = verify(lines, observations_from(lines, scale=1.01))
    assert verdict.confidence == "medium"


def test_three_percent_scale_is_rejected():
    lines = candidate_lines()
    verdict = verify(lines, observations_from(lines, scale=1.03))
    assert verdict.confidence == "rejected"


def test_preview_anchors_cover_beginning_middle_end():
    lines = candidate_lines()
    verdict = verify(lines, observations_from(lines, offset=2.0))
    assert len(verdict.preview_anchors) == 3
    times = [anchor["candidate_time"] for anchor in verdict.preview_anchors]
    assert times == sorted(times)
    assert times[0] < 30 < times[-1]
