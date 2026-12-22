import os

import pytest

from desktop_cleaner import ops
from desktop_cleaner.cleanup import Refusal, finish_cleanup, pending, undo_last
from tests.cleaning import clean, contents, data_folder, owner_files
from tests.documents import docx
from tests.world import SEMAPHORES

REPORT = docx("Sprawozdanie: muteksy", "Moje")


@pytest.fixture(params=["same drive", "another drive"])
def drives(request, monkeypatch):
    if request.param == "another drive":
        monkeypatch.setattr(ops, "same_drive", lambda a, b: False)


@pytest.fixture
def world(world):
    return world.with_archive()


def undo(world):
    return undo_last(world.settings, data_folder(world))


def problems(summary):
    return {path.name: reason for path, reason in summary.problems}


def test_main_test_case_can_be_undone_exactly(world, drives):
    before = owner_files(world.with_desktop())
    summary = clean(world, {"PO_lab5.zip": "Leftover", "Zad1": "Personal folder"})
    assert summary.linked and owner_files(world) != before
    result = undo(world)
    assert owner_files(world) == before
    assert result.problems == [] and len(result.restored) == 14


def test_nothing_is_lost_even_after_undo(world):
    world.with_desktop()
    before = contents(world.root)
    clean(world)
    undo(world)
    assert before <= contents(world.root)


def test_undo_twice_and_undo_without_a_cleanup(world):
    with pytest.raises(Refusal):
        undo(world)
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    clean(world)
    undo(world)
    with pytest.raises(Refusal):
        undo(world)


def test_folders_with_new_files_stay(world):
    world.put(world.desktop, {"sprawozdanie_muteksy.docx": REPORT})
    clean(world)
    world.put(world.uni, {"SO/Lab8/moje.txt": "added later"})
    assert undo(world).problems == []
    assert os.listdir(world.uni / "SO/Lab8") == ["moje.txt"]


def test_edited_original_stays_together_with_its_vault_copy(world):
    world.put(world.desktop, {"sprawozdanie_muteksy.docx": REPORT, "semafory.pdf": SEMAPHORES})
    clean(world)
    (world.uni / "SO/Lab8/sprawozdanie_muteksy.docx").write_bytes(b"edited")
    result = undo(world)
    assert "changed" in problems(result)["sprawozdanie_muteksy.docx"]
    assert (world.uni / "SO/Lab8/sprawozdanie_muteksy.docx").read_bytes() == b"edited"
    assert (world.vault / "SO/Lab 8 - muteksy/sprawozdanie_muteksy.docx").read_bytes() == REPORT
    assert (world.desktop / "semafory.pdf").read_bytes() == SEMAPHORES


def test_edited_vault_copy_stays_and_the_original_comes_back(world):
    world.put(world.desktop, {"sprawozdanie_muteksy.docx": REPORT})
    clean(world)
    copy = world.vault / "SO/Lab 8 - muteksy/sprawozdanie_muteksy.docx"
    copy.write_bytes(b"edited")
    assert "changed" in problems(undo(world))["sprawozdanie_muteksy.docx"]
    assert copy.read_bytes() == b"edited"
    assert (world.desktop / "sprawozdanie_muteksy.docx").read_bytes() == REPORT


def test_new_file_with_the_same_name_on_the_desktop_is_not_touched(world):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    clean(world)
    world.put(world.desktop, {"semafory.pdf": b"new one"})
    assert "another file" in problems(undo(world))["semafory.pdf"]
    assert (world.desktop / "semafory.pdf").read_bytes() == b"new one"
    assert (world.settings.leftovers / "semafory.pdf").read_bytes() == SEMAPHORES


def test_leftover_that_is_gone_keeps_its_vault_copy(world):
    world.put(world.desktop, {"SO_Lab7_notatki.txt": "sygnaly"})
    clean(world)
    (world.settings.leftovers / "SO_Lab7_notatki.txt").unlink()
    assert "no longer" in problems(undo(world))["SO_Lab7_notatki.txt"]
    assert (world.vault / "SO/Lab 7 - sygnały/SO_Lab7_notatki.txt").read_text() == "sygnaly"


def test_edited_note_keeps_its_links(world):
    world.put(world.desktop, {"sprawozdanie_muteksy.docx": REPORT})
    clean(world)
    note = world.vault / "SO/SO.md"
    note.write_bytes(note.read_bytes() + b"my line")
    edited = note.read_bytes()
    assert "changed" in problems(undo(world))["SO.md"]
    assert note.read_bytes() == edited
    assert (world.desktop / "sprawozdanie_muteksy.docx").exists()


def test_undo_waits_for_an_unfinished_merge(world):
    world.put(world.desktop, {"sprawozdanie_muteksy.docx": REPORT})
    clean(world)
    (world.vault / ".git/MERGE_HEAD").write_text("x")
    before = owner_files(world)
    with pytest.raises(Refusal, match="merge"):
        undo(world)
    assert owner_files(world) == before
    (world.vault / ".git/MERGE_HEAD").unlink()
    undo(world)
    assert (world.desktop / "sprawozdanie_muteksy.docx").exists()


def test_new_cleanup_waits_until_the_interrupted_one_is_settled(world, monkeypatch):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})

    def stop(*_):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(ops, "checkpoint", stop)
        with pytest.raises(KeyboardInterrupt):
            clean(world)
    assert pending(data_folder(world))
    with pytest.raises(Refusal, match="interrupted"):
        clean(world)
    finish_cleanup(world.settings, data_folder(world))
    assert (world.settings.leftovers / "semafory.pdf").exists()
    assert pending(data_folder(world)) is None
