import asyncio
import json
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from songhub import db
from songhub.events import Broadcaster
from songhub.lrclib import LrclibClient
from songhub.lyrics import format_lrc
from songhub.pipeline import JobFailure, WorkerCancelled, probe_duration, run_job
from songhub.resolver import candidate_display_lines, resolve_candidates
from songhub.session import SIGNIN_NEEDED_DETAIL
from songhub.source import SourceProvider
from songhub.speech import Aligner, gather_evidence
from songhub.verify import verify

if TYPE_CHECKING:
    from songhub.app import Config
    from songhub.session import YoutubeSession


def verify_and_store(config: "Config", title: str, artist: str, mp3: Path,
                     candidate: dict[str, Any], candidate_id: int,
                     observations: list[dict[str, Any]]) -> str:
    """Verify one candidate against evidence, persist the verdict, and on high
    confidence write the corrected same-stem Lyrics File. Returns confidence."""
    lines = candidate_display_lines(candidate["source_type"], candidate["original_text"])
    verdict = verify(lines, observations)
    stored_verdict = {"high": "verified", "medium": "needs_review"}.get(
        verdict.confidence, verdict.confidence)
    with db.connect(config.db_path) as connection:
        db.update_lyrics_candidate(
            connection, candidate_id,
            verdict=stored_verdict, reason=verdict.reason,
            applied_offset=verdict.offset, fitted_scale=verdict.scale,
            similarity=verdict.similarity, anchor_count=verdict.anchor_count,
            span=verdict.span, residual_fraction=verdict.residual_fraction,
            preview_anchors=json.dumps(verdict.preview_anchors, ensure_ascii=False),
        )
    if verdict.confidence == "high":
        lrc = format_lrc(lines, verdict.offset, title, artist)
        mp3.with_suffix(".lrc").write_text(lrc, encoding="utf-8")
    return verdict.confidence


class Worker:
    """Sequential in-process Download Job worker."""

    def __init__(self, config: "Config", source: SourceProvider, broadcaster: Broadcaster,
                 aligner: Aligner | None, session: "YoutubeSession") -> None:
        self.config = config
        self.source = source
        self.broadcaster = broadcaster
        self.aligner = aligner
        self.session = session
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
                job["source_ref"], job["artist"], job["title"], job["album"],
                duration, self.source, catalog,
            )
        except WorkerCancelled:
            raise
        except Exception:
            resolution, candidates = "missing", []
        with db.connect(self.config.db_path) as connection:
            candidate_ids = db.replace_lyrics_candidates(connection, track_id, candidates)
        if (
            self.config.stt_enabled
            and self.aligner is not None
            and any(candidate["synchronized"] for candidate in candidates)
        ):
            try:
                observations = gather_evidence(self.config.db_path, job["source_ref"], mp3,
                                               self.aligner, timeout=self.config.stt_timeout)
                if observations:
                    resolution = self._verify_candidates(job, mp3, candidates, candidate_ids, observations)
            except WorkerCancelled:
                raise
            except Exception:
                pass  # evidence/verification failure keeps the candidate-only resolution
        with db.connect(self.config.db_path) as connection:
            db.update_track(connection, track_id, lyrics_status=resolution)

    def _verify_candidates(self, job: dict[str, Any], mp3: Path, candidates: list[dict[str, Any]],
                           candidate_ids: list[int], observations: list[dict[str, Any]]) -> str:
        """Verify synchronized candidates in priority order; first high wins."""
        outcomes = []
        for candidate, candidate_id in zip(candidates, candidate_ids):
            if not candidate["synchronized"]:
                continue
            confidence = verify_and_store(
                self.config, job["title"], job["artist"], mp3, candidate, candidate_id, observations,
            )
            if confidence == "high":
                return "verified"
            outcomes.append(confidence)
        if any(outcome == "medium" for outcome in outcomes):
            return "needs_review"
        if outcomes:
            return "missing"  # every synchronized candidate was rejected
        return "needs_review"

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
        renewed = False  # one silent YouTube Session renewal per job (#25)
        while True:
            try:
                reporter = self._reporter(job["id"])
                with db.connect(self.config.db_path) as connection:
                    track = db.find_track(connection, job["source_ref"])
                if track is None:
                    final = await asyncio.to_thread(
                        run_job, self.config, self.source, job, reporter
                    )
                    relative = final.relative_to(self.config.data_dir).as_posix()
                    with db.connect(self.config.db_path) as connection:
                        track = db.insert_track(
                            connection, job["source_ref"], job["title"], job["artist"], job["album"],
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
                signed_in = self.session.state()["signed_in"]
                if failure.bot_check and not renewed and signed_in:
                    # YouTube refused us: refresh the session from the retained
                    # profile and retry at once, without spending an attempt
                    renewed = True
                    self._publish({"type": "job", "id": job["id"], "status": "running",
                                   "stage": "renewing_session"})
                    if await asyncio.to_thread(self.session.renew):
                        continue
                # a bot check with nothing to renew: say what would actually help,
                # instead of inviting a retry that cannot succeed
                detail = SIGNIN_NEEDED_DETAIL if failure.bot_check and not signed_in else failure.detail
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
                        category=failure.category, detail=detail,
                        error_output=failure.output, attempts=attempt + 1,
                    )
                self._publish({
                    "type": "job", "id": job["id"], "status": "failed",
                    "category": failure.category, "detail": detail,
                })
                return
