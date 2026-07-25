from songhub import db
from songhub.filenames import safe_component, stem

HEADERS = {"X-SongHub": "1"}


def seed_track_with_file(config, source_ref="youtube:dQw4w9WgXcQ", title="喜帖街", artist="謝安琪", album="", lrc=False):
    artist_dir = config.library_dir / safe_component(artist)
    artist_dir.mkdir(parents=True, exist_ok=True)
    mp3 = artist_dir / f"{stem(artist, title)}.mp3"
    mp3.write_bytes(b"fake-mp3-bytes")
    if lrc:
        mp3.with_suffix(".lrc").write_text("[00:01.00]line", encoding="utf-8")
    with db.connect(config.db_path) as connection:
        return db.insert_track(
            connection, source_ref, title, artist, album,
            path=str(mp3.relative_to(config.data_dir)),
        )


def test_library_lists_tracks_with_lyrics_status(client, config):
    seed_track_with_file(config, album="Yelling")
    tracks = client.get("/api/tracks").json()["tracks"]
    assert len(tracks) == 1
    track = tracks[0]
    assert track["title"] == "喜帖街"
    assert track["artist"] == "謝安琪"
    assert track["album"] == "Yelling"
    assert track["lyrics_status"] == "missing"
    assert track["path"].endswith("謝安琪 - 喜帖街.mp3")


def edit(client, track_id, **fields):
    body = {"title": "喜帖街", "artist": "謝安琪", "album": ""} | fields
    return client.patch(f"/api/tracks/{track_id}", json=body, headers=HEADERS)


def test_editing_metadata_renames_mp3_and_lrc_together(client, config):
    track = seed_track_with_file(config, lrc=True)
    response = edit(client, track["id"], title="囍帖街 (Live)")
    assert response.status_code == 200

    old_dir = config.library_dir / "謝安琪"
    assert not (old_dir / "謝安琪 - 喜帖街.mp3").exists()
    assert not (old_dir / "謝安琪 - 喜帖街.lrc").exists()
    assert (old_dir / "謝安琪 - 囍帖街 (Live).mp3").is_file()
    assert (old_dir / "謝安琪 - 囍帖街 (Live).lrc").is_file()

    updated = response.json()["track"]
    assert updated["title"] == "囍帖街 (Live)"
    assert updated["path"].endswith("謝安琪 - 囍帖街 (Live).mp3")


def test_editing_artist_moves_to_new_artist_folder(client, config):
    track = seed_track_with_file(config)
    assert edit(client, track["id"], artist="Kay Tse").status_code == 200
    assert (config.library_dir / "Kay Tse" / "Kay Tse - 喜帖街.mp3").is_file()
    assert not (config.library_dir / "謝安琪").exists()  # empty old folder removed


def test_edit_rename_collision_gets_counter(client, config):
    track = seed_track_with_file(config, source_ref="youtube:dQw4w9WgXcQ", title="舊歌")
    seed_track_with_file(config, source_ref="youtube:live4w9WgXc", title="喜帖街")
    assert edit(client, track["id"], title="喜帖街").status_code == 200
    names = sorted(p.name for p in (config.library_dir / "謝安琪").iterdir())
    assert names == ["謝安琪 - 喜帖街 (2).mp3", "謝安琪 - 喜帖街.mp3"]


def test_editing_rewrites_the_embedded_tags(client, config):
    track = seed_track_with_file(config)
    assert edit(client, track["id"], title="囍帖街", album="Binary").status_code == 200

    from mutagen.id3 import ID3

    tags = ID3(config.library_dir / "謝安琪" / "謝安琪 - 囍帖街.mp3")
    assert str(tags["TIT2"]) == "囍帖街"
    assert str(tags["TALB"]) == "Binary"


def test_rename_never_overwrites_an_orphan_lrc(client, config):
    track = seed_track_with_file(config, title="舊歌")
    orphan = config.library_dir / "謝安琪" / "謝安琪 - 喜帖街.lrc"
    orphan.write_text("[00:01.00]orphan", encoding="utf-8")
    assert edit(client, track["id"], title="喜帖街").status_code == 200
    assert orphan.read_text(encoding="utf-8") == "[00:01.00]orphan"
    assert (config.library_dir / "謝安琪" / "謝安琪 - 喜帖街 (2).mp3").is_file()


def test_editing_a_ghost_track_suggests_rescan(client, config):
    track = seed_track_with_file(config)
    (config.data_dir / track["path"]).unlink()
    response = edit(client, track["id"], title="新名")
    assert response.status_code == 409
    assert "掃描" in response.json()["detail"]


def test_edit_requires_title_and_artist(client, config):
    track = seed_track_with_file(config)
    assert edit(client, track["id"], title=" ").status_code == 422


def test_rescan_resolves_ghosts_and_surfaces_strangers(client, config):
    ghost = seed_track_with_file(config, source_ref="youtube:dQw4w9WgXcQ", title="喜帖街")
    kept = seed_track_with_file(config, source_ref="youtube:live4w9WgXc", title="年度之歌")
    (config.data_dir / ghost["path"]).unlink()
    stray = config.library_dir / "陳奕迅" / "陳奕迅 - 富士山下.mp3"
    stray.parent.mkdir(parents=True)
    stray.write_bytes(b"ID3stray")

    response = client.post("/api/library/rescan", headers=HEADERS)
    assert response.status_code == 200
    report = response.json()
    assert [t["title"] for t in report["removed"]] == ["喜帖街"]
    assert report["unknown_files"] == ["library/陳奕迅/陳奕迅 - 富士山下.mp3"]

    tracks = client.get("/api/tracks").json()["tracks"]
    assert [t["id"] for t in tracks] == [kept["id"]]
    assert stray.is_file()  # surfaced, never touched


def test_rescan_surfaces_stray_lrc_but_not_paired_lrc(client, config):
    seed_track_with_file(config, lrc=True)
    stray = config.library_dir / "謝安琪" / "謝安琪 - 別的歌.lrc"
    stray.write_text("[00:01.00]stray", encoding="utf-8")
    report = client.post("/api/library/rescan", headers=HEADERS).json()
    assert report["unknown_files"] == ["library/謝安琪/謝安琪 - 別的歌.lrc"]


def test_rescan_on_healthy_library_reports_nothing(client, config):
    seed_track_with_file(config)
    report = client.post("/api/library/rescan", headers=HEADERS).json()
    assert report == {"removed": [], "unknown_files": []}


def test_track_art_serves_the_embedded_cover(worker_client, config):
    from tests.conftest import confirm, wait_for_job

    job_id = confirm(worker_client).json()["job"]["id"]
    assert wait_for_job(worker_client, job_id)["status"] == "done"
    track = worker_client.get("/api/tracks").json()["tracks"][0]
    response = worker_client.get(f"/api/tracks/{track['id']}/art")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert len(response.content) > 500


def test_track_without_art_returns_404(client, config):
    track = seed_track_with_file(config)
    assert client.get(f"/api/tracks/{track['id']}/art").status_code == 404


def test_the_library_says_which_audio_source_each_track_came_from(client, config):
    """#31 — two recordings of one Song from different Audio Sources sit side
    by side by design, so the Library has to tell them apart."""
    seed_track_with_file(config, source_ref="youtube:dQw4w9WgXcQ", title="喜帖街")
    seed_track_with_file(config, source_ref="qqmusic:004MsGEo3DdNxV", title="喜帖街 (錄音室)")

    tracks = client.get("/api/tracks").json()["tracks"]

    labels = {track["title"]: track["audio_source"] for track in tracks}
    assert labels["喜帖街"] == "YouTube"
    assert labels["喜帖街 (錄音室)"] == "QQ 音樂"


def test_one_site_with_several_extractors_still_reads_as_one_site(client, config):
    seed_track_with_file(config, source_ref="bilibili:BV1x", title="喜帖街")
    seed_track_with_file(config, source_ref="bilibiliaudio:au123", title="喜帖街 (音樂區)")
    labels = {t["title"]: t["audio_source"] for t in client.get("/api/tracks").json()["tracks"]}
    assert labels["喜帖街"] == labels["喜帖街 (音樂區)"] == "嗶哩嗶哩 Bilibili"


def test_an_unlabelled_audio_source_still_names_itself(client, config):
    """1,750 sites cannot all be translated; an untranslated name beats a blank."""
    seed_track_with_file(config, source_ref="zhihu:1234567", title="富士山下")
    assert client.get("/api/tracks").json()["tracks"][0]["audio_source"] == "zhihu"
