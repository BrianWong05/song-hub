"""Removable-volume gateway — the seam between USB Export and the OS.

Only removable volumes are ever surfaced; Song Hub never formats anything.
"""

import plistlib
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class Volume:
    id: str
    name: str
    mount_path: Path
    filesystem: str
    capacity_bytes: int
    free_bytes: int
    removable: bool


class VolumeGateway(Protocol):
    def list_removable(self) -> list[Volume]: ...

    def eject(self, volume_id: str) -> bool: ...


def volume_status(filesystem: str) -> str:
    normalized = filesystem.lower().replace(" ", "").replace("-", "").replace("_", "")
    if "fat32" in normalized or normalized == "msdos":
        return "ready"
    if "exfat" in normalized:
        return "warn_exfat"
    return "unsupported"


class RealVolumeGateway:
    """diskutil-backed on macOS; ctypes drive enumeration on Windows.

    Windows eject is not implemented — the UI directs the user to the
    system tray's safe-removal control instead (recorded limitation)."""

    def list_removable(self) -> list[Volume]:
        if sys.platform == "darwin":
            return self._macos_list()
        if sys.platform == "win32":
            return self._windows_list()
        return []

    def eject(self, volume_id: str) -> bool:
        if sys.platform == "darwin":
            result = subprocess.run(["diskutil", "eject", volume_id], capture_output=True)
            return result.returncode == 0
        return False

    def _macos_list(self) -> list[Volume]:
        try:
            listing = subprocess.run(
                ["diskutil", "list", "-plist", "external", "physical"],
                capture_output=True, check=True,
            )
            data = plistlib.loads(listing.stdout)
        except Exception:
            return []
        volumes = []
        for disk in data.get("AllDisksAndPartitions", []):
            partitions = disk.get("Partitions", [disk])
            for partition in partitions:
                mount = partition.get("MountPoint")
                if not mount:
                    continue
                try:
                    info_raw = subprocess.run(
                        ["diskutil", "info", "-plist", partition["DeviceIdentifier"]],
                        capture_output=True, check=True,
                    )
                    info = plistlib.loads(info_raw.stdout)
                    usage = shutil.disk_usage(mount)
                except Exception:
                    continue
                if not (info.get("RemovableMedia") or info.get("Removable") or info.get("Ejectable")):
                    continue
                volumes.append(Volume(
                    id=mount,
                    name=info.get("VolumeName") or Path(mount).name,
                    mount_path=Path(mount),
                    filesystem=info.get("FilesystemUserVisibleName") or info.get("FilesystemName") or "",
                    capacity_bytes=usage.total,
                    free_bytes=usage.free,
                    removable=True,
                ))
        return volumes

    def _windows_list(self) -> list[Volume]:
        import ctypes

        DRIVE_REMOVABLE = 2
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        volumes = []
        bitmask = kernel32.GetLogicalDrives()
        for index in range(26):
            if not bitmask & (1 << index):
                continue
            root = f"{chr(65 + index)}:\\"
            if kernel32.GetDriveTypeW(root) != DRIVE_REMOVABLE:
                continue
            label = ctypes.create_unicode_buffer(261)
            filesystem = ctypes.create_unicode_buffer(261)
            if not kernel32.GetVolumeInformationW(
                root, label, 261, None, None, None, filesystem, 261,
            ):
                continue
            try:
                usage = shutil.disk_usage(root)
            except OSError:
                continue
            volumes.append(Volume(
                id=root, name=label.value or root, mount_path=Path(root),
                filesystem=filesystem.value, capacity_bytes=usage.total,
                free_bytes=usage.free, removable=True,
            ))
        return volumes
