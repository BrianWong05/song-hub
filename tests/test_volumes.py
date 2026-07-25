from songhub.volumes import volume_status


def test_fat32_is_ready():
    assert volume_status("FAT32") == "ready"
    assert volume_status("MS-DOS FAT32") == "ready"
    assert volume_status("msdos") == "ready"


def test_exfat_warns():
    assert volume_status("ExFAT") == "warn_exfat"
    assert volume_status("exfat") == "warn_exfat"


def test_everything_else_is_unsupported():
    assert volume_status("APFS") == "unsupported"
    assert volume_status("NTFS") == "unsupported"
    assert volume_status("") == "unsupported"


def test_volumes_endpoint_lists_removable_with_status(client, config, volumes, tmp_path):
    volumes.add(tmp_path, name="CAR-USB", filesystem="FAT32")
    volumes.add(tmp_path, name="BACKUP", filesystem="ExFAT")
    volumes.add(tmp_path, name="Macintosh HD", filesystem="APFS", removable=False)

    listed = client.get("/api/export/volumes").json()
    names = [v["name"] for v in listed["volumes"]]
    assert names == ["CAR-USB", "BACKUP"]
    statuses = {v["name"]: v["status"] for v in listed["volumes"]}
    assert statuses == {"CAR-USB": "ready", "BACKUP": "warn_exfat"}
    assert listed["volumes"][0]["free_bytes"] > 0
    assert listed["last_used"] is None


def test_last_used_volume_is_soft_remembered(client, config, volumes, tmp_path):
    volume = volumes.add(tmp_path, name="CAR-USB")
    response = client.post("/api/export/run",
                           json={"volume_id": volume.id, "track_ids": [], "decisions": {}},
                           headers={"X-SongHub": "1"})
    assert response.status_code == 200
    listed = client.get("/api/export/volumes").json()
    assert listed["last_used"] == "CAR-USB"
