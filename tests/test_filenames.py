from songhub.filenames import stem, unique_path


def test_stem_joins_artist_and_title():
    assert stem("謝安琪", "喜帖街") == "謝安琪 - 喜帖街"


def test_fat32_illegal_characters_become_fullwidth():
    assert stem("AC/DC", 'Back? "Yes": <o|k>') == "AC／DC - Back？ ＂Yes＂： ＜o｜k＞"


def test_trailing_dots_and_spaces_are_trimmed():
    assert stem("Artist", "Song... ") == "Artist - Song"


def test_windows_reserved_names_are_suffixed():
    from songhub.filenames import safe_component

    assert safe_component("CON") == "CON_"
    assert safe_component("com3") == "com3_"
    assert safe_component("Console") == "Console"


def test_stem_is_nfc_normalized():
    decomposed = "é"  # é as NFD
    assert "é" in stem("Artist", decomposed)


def test_long_stems_are_capped():
    long_title = "很" * 200
    assert len(stem("Artist", long_title)) <= 80


def test_unique_path_appends_counter_on_collision(tmp_path):
    first = unique_path(tmp_path, "謝安琪 - 喜帖街", ".mp3")
    assert first.name == "謝安琪 - 喜帖街.mp3"
    first.touch()
    second = unique_path(tmp_path, "謝安琪 - 喜帖街", ".mp3")
    assert second.name == "謝安琪 - 喜帖街 (2).mp3"
    second.touch()
    third = unique_path(tmp_path, "謝安琪 - 喜帖街", ".mp3")
    assert third.name == "謝安琪 - 喜帖街 (3).mp3"
