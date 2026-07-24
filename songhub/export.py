"""USB Export engine — plan, staged copy-verify, per-track statuses.

Additive-only: nothing on the drive is ever deleted. Every byte written is
re-read and SHA-256-verified before its final rename (#11)."""

import contextlib
import os
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from songhub import db
from songhub.speech import file_sha256
from songhub.volumes import Volume

if TYPE_CHECKING:
    from songhub.app import Config

EXPORT_ROOT = "SongHub"

Publish = Callable[[dict[str, Any]], None]


class CopyVerifyError(Exception):
    pass


@dataclass
class ExportState:
    running: bool = False
    volume_id: str | None = None
    items: list[dict[str, Any]] = field(default_factory=list)
    possibly_stale: list[str] = field(default_factory=list)
    bytes_needed: int = 0
    error: str | None = None
    cancel: threading.Event = field(default_factory=threading.Event)

    def snapshot(self) -> dict[str, Any]:
        public = [{k: v for k, v in item.items() if not k.startswith("_")} for item in self.items]
        return {
            "running": self.running, "volume_id": self.volume_id,
            "items": public, "possibly_stale": self.possibly_stale,
            "bytes_needed": self.bytes_needed, "error": self.error,
        }


def _sources(config: "Config", track: dict[str, Any]) -> tuple[Path, Path | None]:
    mp3 = config.data_dir / track["path"]
    lrc = mp3.with_suffix(".lrc")
    verified = track["lyrics_status"] == "verified" and lrc.is_file()
    return mp3, (lrc if verified else None)


def _dest(volume: Volume, track: dict[str, Any]) -> Path:
    inner = Path(track["path"]).relative_to("library")
    return volume.mount_path / EXPORT_ROOT / inner


def plan_export(config: "Config", volume: Volume, track_ids: list[int]) -> ExportState:
    state = ExportState(volume_id=volume.id)
    with db.connect(config.db_path) as connection:
        known_stems = {Path(t["path"]).with_suffix("").name for t in db.list_tracks(connection)}
        tracks = [db.get_track(connection, track_id) for track_id in track_ids]

    bytes_needed = 0
    for track_id, track in zip(track_ids, tracks):
        item: dict[str, Any] = {"track_id": track_id, "status": "not_attempted",
                                "lyricless": True, "detail": None, "bytes": 0}
        if track is None:
            item |= {"action": "missing", "title": "?", "artist": "?"}
            state.items.append(item)
            continue
        item |= {"title": track["title"], "artist": track["artist"]}
        mp3, lrc = _sources(config, track)
        if not mp3.is_file():
            item["action"] = "missing"
            state.items.append(item)
            continue
        item["lyricless"] = lrc is None
        item["bytes"] = mp3.stat().st_size + (lrc.stat().st_size if lrc else 0)
        dest_mp3 = _dest(volume, track)
        dest_lrc = dest_mp3.with_suffix(".lrc")
        # note: pair hashing is O(bytes already on the stick) per plan — fine
        # for car sticks, revisit if plans ever feel slow on huge drives
        if dest_mp3.exists():
            same_mp3 = file_sha256(dest_mp3) == file_sha256(mp3)
            same_lrc = (
                lrc is None
                or (dest_lrc.exists() and file_sha256(dest_lrc) == file_sha256(lrc))
            )
            item["action"] = "already" if same_mp3 and same_lrc else "conflict"
        else:
            item["action"] = "copy"
            bytes_needed += item["bytes"]
        item["_track"] = track
        state.items.append(item)

    state.possibly_stale = sorted(
        str(path.relative_to(volume.mount_path))
        for pattern in ("*.mp3", "*.lrc")
        for path in (volume.mount_path / EXPORT_ROOT).rglob(pattern)
        if path.with_suffix("").name not in known_stems
    ) if (volume.mount_path / EXPORT_ROOT).is_dir() else []

    state.bytes_needed = bytes_needed
    return state


def stage_verified(source: Path, dest: Path, on_stage: Callable[[str], None]) -> Path:
    """Copy to a temp name beside dest, flush, re-read, SHA-256-verify.
    Returns the verified temp path; the caller renames. One retry."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.parent / f".songhub-tmp-{dest.name}"
    source_sha = file_sha256(source)
    for attempt in (1, 2):
        on_stage("copying")
        with source.open("rb") as src, temp.open("wb") as out:
            shutil.copyfileobj(src, out)
            out.flush()
            os.fsync(out.fileno())
        on_stage("verifying")
        if file_sha256(temp) == source_sha:
            return temp
        with contextlib.suppress(OSError):
            temp.unlink()
    raise CopyVerifyError(dest.name)


def copy_pair_verified(mp3_source: Path, mp3_dest: Path, lrc_source: Path | None,
                       on_stage: Callable[[str], None]) -> None:
    """Stage and verify the whole pair before either file gets its final name,
    so a failed LRC can never strand a final-named MP3 (#5: pair unit)."""
    staged: list[tuple[Path, Path]] = []
    try:
        staged.append((stage_verified(mp3_source, mp3_dest, on_stage), mp3_dest))
        if lrc_source is not None:
            lrc_dest = mp3_dest.with_suffix(".lrc")
            staged.append((stage_verified(lrc_source, lrc_dest, on_stage), lrc_dest))
        for temp, dest in staged:
            temp.replace(dest)  # verify-then-rename; FAT32 rename is not atomic
    except BaseException:
        for temp, _ in staged:
            with contextlib.suppress(OSError):
                temp.unlink()
        raise


def run_export(config: "Config", volume: Volume, state: ExportState,
               decisions: dict[str, str], publish: Publish) -> None:
    """Synchronous export run; state.items must come from plan_export."""
    total = len(state.items)
    aborted = False
    for index, item in enumerate(state.items):
        if aborted or state.cancel.is_set():
            break  # remaining items keep not_attempted
        action = item.get("action")
        decision = decisions.get(str(item["track_id"]))

        def stage(name: str, item: dict[str, Any] = item, index: int = index) -> None:
            publish({"type": "export", "index": index + 1, "total": total,
                     "track_id": item["track_id"], "stage": name})

        if action == "missing":
            item["status"] = "failed"
            item["detail"] = "找不到來源檔案，請先重新掃描曲庫。"
        elif action == "already":
            item["status"] = "already"
        elif action == "conflict" and decision != "replace":
            item["status"] = "skipped"
        else:
            track = item["_track"]
            mp3, lrc = _sources(config, track)
            dest_mp3 = _dest(volume, track)
            try:
                copy_pair_verified(mp3, dest_mp3, lrc, stage)
                item["status"] = "replaced" if action == "conflict" else "exported"
            except CopyVerifyError:
                item["status"] = "failed"
                item["detail"] = "寫入後校驗失敗，已重試一次仍不符。"
            except OSError as error:
                item["status"] = "failed"
                item["detail"] = "隨身碟中斷或空間不足。"
                state.error = f"匯出中斷：{error.strerror or error}"
                aborted = True
        stage("done")
    state.running = False
    publish({"type": "export", "finished": True})
