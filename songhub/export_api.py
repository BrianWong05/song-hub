"""USB Export routes — the first route family split out of create_app."""

import asyncio
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from songhub import db
from songhub.events import Broadcaster
from songhub.export import ExportState, plan_export, run_export
from songhub.volumes import Volume, VolumeGateway, volume_status

if TYPE_CHECKING:
    from songhub.app import Config

LAST_VOLUME_KEY = "export.last_volume_name"


class PlanRequest(BaseModel):
    volume_id: str
    track_ids: list[int]


class RunRequest(PlanRequest):
    decisions: dict[str, str] = {}


class EjectRequest(BaseModel):
    volume_id: str


def create_export_router(config: "Config", gateway: VolumeGateway,
                         broadcaster: Broadcaster) -> APIRouter:
    router = APIRouter(prefix="/api/export")
    state = ExportState()
    run_task: asyncio.Task[None] | None = None

    def volume_payload(volume: Volume) -> dict[str, Any]:
        return {
            "id": volume.id, "name": volume.name, "filesystem": volume.filesystem,
            "status": volume_status(volume.filesystem),
            "capacity_bytes": volume.capacity_bytes, "free_bytes": volume.free_bytes,
        }

    def resolve_volume(volume_id: str) -> Volume:
        volume = next((v for v in gateway.list_removable() if v.id == volume_id), None)
        if volume is None:
            raise HTTPException(status_code=404, detail="找不到隨身碟，可能已拔出。")
        if volume_status(volume.filesystem) == "unsupported":
            raise HTTPException(
                status_code=422,
                detail="這個隨身碟的格式不支援。請用系統的磁碟工具格式化為 FAT32 後再試（Song Hub 不會代為格式化）。",
            )
        return volume

    @router.get("/volumes")
    def volumes() -> dict[str, object]:
        with db.connect(config.db_path) as connection:
            last_used = db.get_setting(connection, LAST_VOLUME_KEY)
        return {
            "volumes": [volume_payload(volume) for volume in gateway.list_removable()],
            "last_used": last_used,
        }

    @router.post("/plan")
    def plan(request: PlanRequest) -> dict[str, object]:
        volume = resolve_volume(request.volume_id)
        planned = plan_export(config, volume, request.track_ids)
        payload = planned.snapshot()
        payload["free_bytes"] = volume.free_bytes
        return payload

    @router.post("/run")
    async def run(request: RunRequest) -> dict[str, object]:
        nonlocal state, run_task
        if state.running:
            raise HTTPException(status_code=409, detail="已有匯出正在進行。")
        # claim before any await so overlapping POSTs can't both pass the guard
        state.running = True
        try:
            volume = resolve_volume(request.volume_id)
            planned = await asyncio.to_thread(plan_export, config, volume, request.track_ids)
            replace_bytes = sum(
                item["bytes"]
                for item in planned.items
                if item.get("action") == "conflict"
                and request.decisions.get(str(item["track_id"])) == "replace"
            )
            needed = planned.bytes_needed + replace_bytes
            if needed > volume.free_bytes:
                shortfall = needed - volume.free_bytes
                raise HTTPException(
                    status_code=422,
                    detail=f"隨身碟空間不足，還差 {shortfall / 1_000_000:.1f} MB。",
                )
            with db.connect(config.db_path) as connection:
                db.set_setting(connection, LAST_VOLUME_KEY, volume.name)
        except BaseException:
            state.running = False
            raise
        planned.running = True
        state = planned
        loop = asyncio.get_running_loop()

        def publish(event: dict[str, Any]) -> None:
            loop.call_soon_threadsafe(broadcaster.publish, event)

        async def drive() -> None:
            try:
                await asyncio.to_thread(
                    run_export, config, volume, planned, request.decisions, publish,
                )
            finally:
                planned.running = False

        run_task = asyncio.create_task(drive())
        return planned.snapshot()

    @router.get("/status")
    def status() -> dict[str, object]:
        return state.snapshot()

    @router.post("/cancel")
    def cancel() -> dict[str, object]:
        state.cancel.set()
        return {"cancelling": True}

    @router.post("/eject")
    def eject(request: EjectRequest) -> dict[str, object]:
        if state.running:
            raise HTTPException(status_code=409, detail="匯出仍在進行，請先等待完成。")
        return {"ejected": gateway.eject(request.volume_id)}

    return router
