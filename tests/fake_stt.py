"""Scripted fake STT worker for supervision-protocol and verification tests.

Usage: python fake_stt.py <mode> [statefile]
Modes: ok | slow | sparse | unrelated | crash_once | fatal | dead

LINES/OBSERVATIONS are the single source of truth shared with test fixtures:
observations sit a constant +2.5 s after the caption times (the offset the
verifier must recover).
"""

import json
import sys
import time
from pathlib import Path

LINE_TEXTS = [
    "城市燈光在窗邊慢慢退後",
    "熟悉旋律陪我走過夜色",
    "每個路口都有新的選擇",
    "回頭一看仍然記得最初",
    "明天的路正在遠方等候",
    "我把這首歌帶上旅程",
    "讓沿途風景替心情伴奏",
    "下一段故事慢慢開始",
]
LINES = [(10.0 + 7.0 * index, text) for index, text in enumerate(LINE_TEXTS)]
TRUE_OFFSET = 2.5

OBSERVATIONS = [
    {"start": time_point + TRUE_OFFSET, "end": time_point + TRUE_OFFSET + 4.0, "text": text}
    for time_point, text in LINES
]
SPARSE_OBSERVATIONS = [OBSERVATIONS[0], OBSERVATIONS[4], OBSERVATIONS[7]]
UNRELATED_OBSERVATIONS = [
    {"start": obs["start"], "end": obs["end"], "text": junk}
    for obs, junk in zip(OBSERVATIONS, [
        "完全不同的內容一", "亂數字句子二", "今天天氣很好三", "無關的歌詞四",
        "另一首歌五", "不是這首六", "隨便說話七", "毫無關聯八",
    ])
]


def captions_vtt() -> str:
    blocks = ["WEBVTT", "Language: yue", ""]
    for time_point, text in LINES:
        start_m, start_s = divmod(time_point, 60)
        end_m, end_s = divmod(time_point + 6.0, 60)
        blocks.append(f"00:{int(start_m):02d}:{start_s:06.3f} --> 00:{int(end_m):02d}:{end_s:06.3f}")
        blocks.append(text)
        blocks.append("")
    return "\n".join(blocks)


def emit(payload):
    print(json.dumps(payload, ensure_ascii=False), flush=True)


def main():
    mode = sys.argv[1]
    statefile = Path(sys.argv[2]) if len(sys.argv) > 2 else None

    if mode == "dead":
        sys.exit(1)

    if mode == "fatal":
        emit({"event": "fatal", "message": "ModuleNotFoundError: No module named 'funasr'"})
        sys.exit(1)

    if mode == "crash_once" and statefile is not None and not statefile.exists():
        statefile.write_text("crashed")
        emit({"event": "ready", "model": "fake-stt"})
        line = sys.stdin.readline()  # receive one request, then die mid-flight
        if line:
            sys.exit(1)
        sys.exit(1)

    observations = {
        "sparse": SPARSE_OBSERVATIONS,
        "unrelated": UNRELATED_OBSERVATIONS,
    }.get(mode, OBSERVATIONS)

    emit({"event": "ready", "model": "fake-stt"})
    for line in sys.stdin:
        request = json.loads(line)
        if mode == "slow":
            time.sleep(10)
        emit({
            "id": request["id"],
            "event": "result",
            "observations": observations,
            "audio_path": request["audio_path"],
        })


if __name__ == "__main__":
    main()
