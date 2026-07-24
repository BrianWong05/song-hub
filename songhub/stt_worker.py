"""Resident SenseVoice STT worker — run as `python -m songhub.stt_worker`.

Requires the `stt` extra (`uv sync --extra stt`), which installs the pinned
`funasr==1.3.28` per issue #12. Speaks the JSON-lines protocol supervised by
songhub.speech.SpeechAligner. Real-model behavior is validated by the
user-owned local acceptance set, not the offline test suite.
"""

import json
import sys
from typing import Any

MODEL_NAME = "iic/SenseVoiceSmall"


def emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False), flush=True)


def observations_from(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    observations = []
    for result in results:
        timestamps = result.get("timestamp") or []
        text = (result.get("text") or "").strip()
        if not text or not timestamps:
            continue
        observations.append({
            "start": timestamps[0][0] / 1000.0,
            "end": timestamps[-1][-1] / 1000.0,
            "text": text,
            "token_timestamps": [[start / 1000.0, end / 1000.0] for start, end in timestamps],
        })
    return observations


def main() -> None:
    try:
        from funasr import AutoModel

        model = AutoModel(
            model=MODEL_NAME,
            vad_model="fsmn-vad",
            vad_kwargs={"max_single_segment_time": 30000},
            device="cpu",  # pinned CPU worker per #12
            disable_update=True,
        )
    except Exception as error:
        emit({"event": "fatal", "message": repr(error)})
        sys.exit(1)

    emit({"event": "ready", "model": f"{MODEL_NAME} (funasr 1.3.28)"})
    for line in sys.stdin:
        request: dict[str, Any] = {}
        try:
            request = json.loads(line)
            results = model.generate(
                input=request["audio_path"],
                language="yue",
                use_itn=False,
                output_timestamp=True,
            )
            emit({"id": request.get("id"), "event": "result",
                  "observations": observations_from(results)})
        except Exception as error:
            emit({"id": request.get("id"), "event": "error", "message": repr(error)})


if __name__ == "__main__":
    main()
