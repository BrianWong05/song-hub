"""Scripted fake STT worker for supervision-protocol tests.

Usage: python fake_stt.py <mode> [statefile]
Modes: ok | slow | crash_once | dead
"""

import json
import sys
import time
from pathlib import Path

OBSERVATIONS = [
    {"start": 52.1, "end": 58.9, "text": "城市燈光在窗邊慢慢退後"},
    {"start": 59.0, "end": 66.4, "text": "熟悉旋律陪我走過夜色"},
]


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

    emit({"event": "ready", "model": "fake-stt"})
    for line in sys.stdin:
        request = json.loads(line)
        if mode == "slow":
            time.sleep(10)
        emit({
            "id": request["id"],
            "event": "result",
            "observations": OBSERVATIONS,
            "audio_path": request["audio_path"],
        })


if __name__ == "__main__":
    main()
