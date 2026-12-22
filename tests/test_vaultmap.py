import pytest

from desktop_cleaner.vaultmap import VaultMap, table_rows


@pytest.fixture
def vault(world):
    return VaultMap.build(world.with_archive().settings)


def test_labs_are_found_with_their_folders(vault, world):
    lab, = vault["SO"].labs_for(8)
    assert lab.folder == world.vault / "SO" / "Lab 8 - muteksy"
    lab, = vault["Fizyka 2"].labs_for(41)
    assert lab.folder.name == "Ćw 41 - Krążek Maxwella"
    assert vault["SO"].labs_for(10) == []


def test_materials_folder(vault, world):
    assert vault["AOK"].materials == world.vault / "AOK" / "Materiały"
    assert vault["Fizyka 2"].materials == world.vault / "Fizyka 2" / "Laboratoria" / "Materiały"
    assert vault["SO"].materials is None


def test_two_latest_labs_and_newer_ones_are_recent(vault):
    so = vault["SO"]
    assert [n for n in range(1, 12) if so.is_recent(n)] == [8, 9, 10, 11]
    assert not so.is_recent(None)


def test_recent_labs_from_the_index_table(world):
    world.with_archive()
    note = world.vault / "Fizyka 2/Laboratoria/Laboratoria.md"
    note.write_text(note.read_text("utf-8") + "| 12 | Soczewki | |\n", "utf-8")
    physics = VaultMap.build(world.settings)["Fizyka 2"]
    assert [n for n in (41, 5, 12) if physics.is_recent(n)] == [5, 12]
    assert physics.is_recent(7)     # not in the table yet, so it is new


def test_existing_uni_folders_match_in_any_spelling(vault, world):
    assert vault["AOK"].uni_folders(4) == [world.uni / "AOK" / "LAB4"]
    assert vault["SWB"].uni_folders(3) == [world.uni / "SWB" / "lab3swb"]


def test_new_uni_folder_follows_the_spelling_of_its_neighbours(vault, world):
    assert vault["AOK"].uni_folders(6) == [world.uni / "AOK" / "LAB6"]
    assert vault["SO"].uni_folders(8) == [world.uni / "SO" / "Lab8"]
    assert vault["SWB"].uni_folders(4) == [world.uni / "SWB" / "lab4swb"]


def test_subject_without_lab_folders_in_uni_uses_its_root(vault, world):
    assert vault["Fizyka 2"].uni_folders(5) == [world.uni / "Fiz Laby"]


def test_homework_folder_is_a_separate_lab(world):
    world.with_archive()
    for path in ("Lab 2 - Pojazd", "Lab 2 PD - Parkingi"):
        (world.vault / "PO" / path).mkdir()
    for path in ("lab2", "lab2pd"):
        (world.uni / "PO" / path).mkdir()
    po = VaultMap.build(world.settings)["PO"]
    assert [lab.folder.name for lab in po.labs_for(2)] == ["Lab 2 - Pojazd"]
    assert [lab.folder.name for lab in po.labs_for(2, "pd")] == ["Lab 2 PD - Parkingi"]
    assert po.uni_folders(2, "pd") == [world.uni / "PO" / "lab2pd"]


def test_two_folders_for_one_lab_are_both_returned(world):
    world.with_archive()
    for path in ("Lab 3 - Kolekcje", "Lab 3 - Lista dwukierunkowa"):
        (world.vault / "PO" / path).mkdir()
    assert len(VaultMap.build(world.settings)["PO"].labs_for(3)) == 2


def test_task_folder_inside_a_lab(vault, world):
    lab, = vault["PO"].labs_for(5)
    assert lab.folder_for_task(1) == lab.folder / "Zad1"
    assert lab.folder_for_task(7) == lab.folder
    assert lab.folder_for_task(None) == lab.folder


def test_missing_subject_folder_is_an_empty_subject(world):
    (world.vault / "AOK").mkdir()
    vault = VaultMap.build(world.settings)
    assert vault["SO"].labs == [] and vault["SO"].is_recent(1)


def test_table_rows_understand_escaped_pipes():
    text = "| Lab | Pliki |\r\n|---|:--:|\r\n| 6 | [[a/b\\|c]], x |\r\ntext | not a table\r\n"
    assert [row.cells for row in table_rows(text)] == [["Lab", "Pliki"], ["6", "[[a/b\\|c]], x"]]
