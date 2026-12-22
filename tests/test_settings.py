import json
import os
from pathlib import Path

import pytest

from desktop_cleaner import winfs
from desktop_cleaner.settings import Settings, Subject, check_places, discover_subjects


@pytest.fixture
def places(tmp_path):
    desktop, vault = tmp_path / "Desktop", tmp_path / "Notes" / "UNI"
    for folder in (desktop / "UNI" / "SO", desktop / "UNI" / "PO", vault / "SO", vault / "PO"):
        folder.mkdir(parents=True)
    return Settings(vault=vault, desktop=desktop, personal=tmp_path / "Documents" / "From Desktop")


def test_desktop_location_comes_from_windows():
    assert winfs.desktop_folder().is_dir()
    assert Settings(vault=Path("D:/Notes")).desktop == winfs.desktop_folder()


def test_uni_and_leftovers_default_to_the_desktop(places):
    assert places.uni == places.desktop / "UNI"
    assert places.leftovers == places.desktop / "_do_usuniecia"


def test_settings_survive_a_round_trip_with_polish_characters(tmp_path, places):
    places.subjects = [
        Subject("Fizyka 2", vault="Fizyka 2/Laboratoria", uni="Fiz Laby", lab_words=["Ćw"],
                order="index", uni_lab_folders=False, index="Laboratoria.md"),
    ]
    places.save(tmp_path / "data" / "settings.json")
    assert Settings.load(tmp_path / "data" / "settings.json") == places
    assert "Ćw" in (tmp_path / "data" / "settings.json").read_text("utf-8")


def test_unknown_setting_is_an_error_not_ignored(tmp_path):
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({"vault": "D:/Notes", "vualt": "x"}), "utf-8")
    with pytest.raises(ValueError, match="vualt"):
        Settings.load(file)


def test_good_places_have_no_problems(places):
    assert check_places(places) == []


@pytest.mark.parametrize("name", ["desktop", "uni", "vault"])
def test_missing_place_is_reported(places, tmp_path, name):
    setattr(places, name, tmp_path / "gone")
    assert any("gone" in problem for problem in check_places(places))


def test_place_that_is_a_file_is_reported(places, tmp_path):
    (tmp_path / "file").write_text("x")
    places.vault = tmp_path / "file"
    assert check_places(places)


def test_empty_vault_is_reported_because_it_is_probably_the_wrong_folder(places, tmp_path):
    (tmp_path / "empty").mkdir()
    places.vault = tmp_path / "empty"
    assert any("empty" in problem for problem in check_places(places))


@pytest.mark.parametrize("name", ["vault", "personal"])
def test_vault_and_personal_folder_must_be_outside_the_desktop(places, name):
    inside = places.desktop / "x"
    (inside / "SO").mkdir(parents=True)
    setattr(places, name, inside)
    assert any("inside the Desktop" in problem for problem in check_places(places))


def test_subjects_are_discovered_from_folders(places):
    (places.vault / "_Szablony").mkdir()
    (places.vault / ".obsidian").mkdir()
    (places.vault / "SWB").mkdir()
    subjects = {s.name: s for s in discover_subjects(places)}
    assert set(subjects) == {"SO", "PO", "SWB"}
    assert subjects["SO"].index == "SO.md"
    assert subjects["SWB"].uni == "SWB"


def test_long_paths_can_be_used(tmp_path):
    deep = tmp_path.joinpath(*["a very long folder name with Polish żółć " + str(i) for i in range(9)])
    assert len(str(deep)) > 300
    os.makedirs(winfs.long(deep))
    file = deep / "x.txt"
    Path(winfs.long(file)).write_text("ok")
    assert Path(winfs.long(file)).read_text() == "ok"
    assert winfs.plain(winfs.long(file)) == file
