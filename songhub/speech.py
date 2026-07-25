"""Speech Aligner — supervises the resident STT worker subprocess.

JSON-lines over stdio: worker emits {"event": "ready"} once warm, then answers
{"id", "command": "analyze", "audio_path"} requests with {"id", "event":
"result", "observations": [...]} or {"id", "event": "error", ...}.
"""

import hashlib
import itertools
import json
import queue
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Protocol

from songhub import db

ANALYSIS_TIMEOUT_SECONDS = 60.0
Observation = dict[str, Any]


class Aligner(Protocol):
    status: str
    model: str | None

    def analyze(self, audio_path: Path, timeout: float = ANALYSIS_TIMEOUT_SECONDS) -> list[Observation] | None: ...


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def gather_evidence(db_path: Path, source_ref: str, audio: Path, aligner: Aligner,
                    timeout: float = ANALYSIS_TIMEOUT_SECONDS) -> list[Observation] | None:
    """Cache-first speech evidence for a Library Track's audio."""
    sha = file_sha256(audio)
    with db.connect(db_path) as connection:
        cached = db.get_stt_evidence(connection, source_ref, sha)
    if cached is not None:
        return cached
    with tempfile.TemporaryDirectory(prefix="songhub-stt-") as workdir:
        wav = prepare_audio(audio, Path(workdir))
        if wav is None:
            return None
        observations = aligner.analyze(wav, timeout=timeout)
    if observations is None:
        return None
    with db.connect(db_path) as connection:
        db.put_stt_evidence(connection, source_ref, sha, aligner.model, observations)
    return observations


def prepare_audio(source: Path, dest_dir: Path) -> Path | None:
    """Temporary mono 16 kHz WAV for inference; caller owns dest_dir cleanup."""
    wav = dest_dir / "stt-input.wav"
    result = subprocess.run(
        ["ffmpeg", "-y", "-i", str(source), "-vn", "-ac", "1", "-ar", "16000", str(wav)],
        capture_output=True,
    )
    if result.returncode != 0 or not wav.exists():
        return None
    return wav


class SpeechAligner:
    def __init__(self, worker_cmd: list[str] | None = None,
                 restart_backoffs: tuple[float, ...] = (1.0, 5.0, 30.0)) -> None:
        self.worker_cmd = worker_cmd or [sys.executable, "-m", "songhub.stt_worker"]
        self.restart_backoffs = restart_backoffs
        self.status = "starting"
        self.model: str | None = None
        self.last_error: str | None = None
        self._proc: subprocess.Popen[str] | None = None
        self._responses: queue.Queue[dict[str, Any]] = queue.Queue()
        self._request_ids = itertools.count(1)
        self._analyze_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._supervise, daemon=True, name="stt-supervisor")
        self._thread.start()

    def shutdown(self) -> None:
        self._stop.set()
        if self._proc is not None and self._proc.poll() is None:
            self._proc.kill()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _supervise(self) -> None:
        consecutive_failures = 0
        while not self._stop.is_set():
            became_ready = self._run_worker_once()
            if self._stop.is_set():
                return
            consecutive_failures = 0 if became_ready else consecutive_failures + 1
            if consecutive_failures > len(self.restart_backoffs):
                self.status = "unavailable"
                print(f"語音辨識無法使用：{self.last_error or '啟動失敗'}（如未安裝語音元件，請執行 uv sync --extra stt）")
                return
            self.status = "restarting"
            index = min(max(consecutive_failures - 1, 0), len(self.restart_backoffs) - 1)
            if self._stop.wait(self.restart_backoffs[index]):
                return

    def _run_worker_once(self) -> bool:
        became_ready = False
        try:
            self._proc = subprocess.Popen(
                self.worker_cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, bufsize=1,
            )
        except OSError:
            return False
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if message.get("event") == "ready":
                became_ready = True
                self.model = message.get("model")
                self.status = "ready"
            elif message.get("event") == "fatal":
                self.last_error = str(message.get("message"))
            else:
                self._responses.put(message)
        # EOF — the worker died; unblock any waiting analyze
        self._responses.put({"event": "worker_died"})
        return became_ready

    def analyze(self, audio_path: Path, timeout: float = ANALYSIS_TIMEOUT_SECONDS) -> list[Observation] | None:
        """Timestamped observations, or None on any failure. On timeout the
        worker is killed and restarted — the 60 s cap reclaims the process."""
        deadline = time.monotonic() + timeout
        while self.status in ("starting", "restarting") and time.monotonic() < deadline:
            time.sleep(0.05)  # warm-up shares the analysis budget
        if self.status != "ready":
            return None
        with self._analyze_lock:
            proc = self._proc
            if proc is None or proc.poll() is not None or proc.stdin is None:
                return None
            while not self._responses.empty():
                self._responses.get_nowait()
            request_id = next(self._request_ids)
            try:
                proc.stdin.write(json.dumps({"id": request_id, "command": "analyze",
                                             "audio_path": str(audio_path)}) + "\n")
                proc.stdin.flush()
            except OSError:
                return None
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    proc.kill()
                    return None
                try:
                    message = self._responses.get(timeout=remaining)
                except queue.Empty:
                    proc.kill()
                    return None
                if message.get("event") == "worker_died":
                    return None
                # note: a caller that spent its whole deadline queued on the
                # lock would kill a healthy worker here — harmless while the
                # sequential Download Job worker is the only caller
                if message.get("id") != request_id:
                    continue  # stale response from a timed-out request
                if message.get("event") == "result":
                    observations = message.get("observations")
                    return observations if isinstance(observations, list) else None
                return None
