import asyncio
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from songhub import db
from songhub.events import Broadcaster
from songhub.lrclib import LrclibClient
from songhub.pipeline import JobFailure, WorkerCancelled, probe_duration, run_job
from songhub.resolver import resolve_candidates
from songhub.source import SourceProvider
from songhub.speech import SpeechAligner, gather_evidence

if TYPE_CHECKING:
    from songhub.app import Config


class Worker:
    """Sequential in-process Download Job worker."""

    def __init__(self, config: "Config", source: SourceProvider, broadcaster: Broadcaster,
                 aligner: SpeechAligner | None = None) -> None:
        self.config = config
        self.source = source
        self.broadcaster = broadcaster
        self.aligner = aligner
        self.nudge = asyncio.Event()
        self.cancel = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None

    def _publish(self, event: dict[str, Any]) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self.broadcaster.publish, event)

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        while True:
            job = await asyncio.to_thread(self._claim_next)
            if job is None:
                try:
                    await asyncio.wait_for(self.nudge.wait(), timeout=1.0)
                except TimeoutError:
                    pass
                self.nudge.clear()
                continue
            await self._process(job)

    def _resolve_lyrics(self, job: dict[str, Any], track_id: int, mp3: Path, report: Any) -> None:
        """Lyrics acquisition never fails the Download Job (#19 AC2)."""
        try:
            report(stage="lyrics")
            duration = probe_duration(mp3)
            catalog = self.config.lyrics_catalog or LrclibClient()
            resolution, candidates = resolve_candidates(
                job["video_id"], job["artist"], job["title"], job["album"],
                duration, self.source, catalog,
            )
        except WorkerCancelled:
            raise
        except Exception:
            resolution, candidates = "missing", []
        with db.connect(self.config.db_path) as connection:
            db.replace_lyrics_candidates(connection, track_id, candidates)
            db.update_track(connection, track_id, lyrics_status=resolution)
        if (
            self.config.stt_enabled
            and self.aligner is not None
            and any(candidate["synchronized"] for candidate in candidates)
        ):
            try:
                # evidence for #21's verification; failure degrades silently
                gather_evidence(self.config.db_path, job["video_id"], mp3,
                                self.aligner, timeout=self.config.stt_timeout)
            except Exception:
                pass

    def _claim_next(self) -> dict[str, Any] | None:
        with db.connect(self.config.db_path) as connection:
            job = db.next_queued_job(connection)
            if job is not None:
                db.update_job(connection, job["id"], status="running", stage="checking")
        return job

    def _reporter(self, job_id: int) -> Any:
        last_stage: str | None = None

        def report(stage: str, progress: float | None = None, speed: float | None = None) -> None:
            nonlocal last_stage
            # checkpoint: raising here aborts yt-dlp mid-download and stops the
            # pipeline before any file can land after shutdown began
            if self.cancel.is_set():
                raise WorkerCancelled()
            if stage != last_stage:
                last_stage = stage
                with db.connect(self.config.db_path) as connection:
                    db.update_job(connection, job_id, stage=stage)
            self._publish({
                "type": "job", "id": job_id, "status": "running",
                "stage": stage, "progress": progress, "speed": speed,
            })

        return report

    async def _process(self, job: dict[str, Any]) -> None:
        backoffs = self.config.retry_backoff_seconds
        attempt = 0
        while True:
            try:
                reporter = self._reporter(job["id"])
                with db.connect(self.config.db_path) as connection:
                    track = db.find_track(connection, job["video_id"])
                if track is None:
                    final = await asyncio.to_thread(
                        run_job, self.config, self.source, job, reporter
                    )
                    relative = final.relative_to(self.config.data_dir).as_posix()
                    with db.connect(self.config.db_path) as connection:
                        track = db.insert_track(
                            connection, job["video_id"], job["title"], job["artist"], job["album"],
                            path=relative,
                        )
                else:
                    # a prior run landed the MP3 and was interrupted during the
                    # lyrics stage — preserve it and resume with lyrics only
                    final = self.config.data_dir / track["path"]
                await asyncio.to_thread(self._resolve_lyrics, job, track["id"], final, reporter)
                with db.connect(self.config.db_path) as connection:
                    db.update_job(
                        connection, job["id"], status="done", stage=None,
                        attempts=attempt + 1, category=None, detail=None, error_output=None,
                    )
                self._publish({"type": "job", "id": job["id"], "status": "done"})
                return
            except WorkerCancelled:
                return  # lifespan shutdown marks the row interrupted
            except JobFailure as failure:
                if failure.retryable and attempt < len(backoffs):
                    with db.connect(self.config.db_path) as connection:
                        db.update_job(connection, job["id"], stage="retry_wait")
                    self._publish({
                        "type": "job", "id": job["id"], "status": "running",
                        "stage": "retry_wait", "attempt": attempt + 1,
                    })
                    await asyncio.sleep(backoffs[attempt])
                    attempt += 1
                    continue
                with db.connect(self.config.db_path) as connection:
                    db.update_job(
                        connection, job["id"], status="failed", stage=None,
                        category=failure.category, detail=failure.detail,
                        error_output=failure.output, attempts=attempt + 1,
                    )
                self._publish({
                    "type": "job", "id": job["id"], "status": "failed",
                    "category": failure.category, "detail": failure.detail,
                })
                return
