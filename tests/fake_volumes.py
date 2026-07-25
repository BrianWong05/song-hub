from pathlib import Path

from songhub.volumes import Volume


class FakeVolumeGateway:
    """Temp directories posing as removable sticks."""

    def __init__(self):
        self.volumes: list[Volume] = []
        self.eject_result = True
        self.ejected: list[str] = []

    def add(self, base: Path, name="CAR-USB", filesystem="FAT32",
            capacity=64_000_000_000, free=32_000_000_000, removable=True) -> Volume:
        mount = base / name
        mount.mkdir(parents=True, exist_ok=True)
        volume = Volume(
            id=str(mount), name=name, mount_path=mount, filesystem=filesystem,
            capacity_bytes=capacity, free_bytes=free, removable=removable,
        )
        self.volumes.append(volume)
        return volume

    def list_removable(self) -> list[Volume]:
        return [v for v in self.volumes if v.removable and v.mount_path.is_dir()]

    def eject(self, volume_id: str) -> bool:
        self.ejected.append(volume_id)
        return self.eject_result
