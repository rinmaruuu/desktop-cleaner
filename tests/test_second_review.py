"""Departures from the specification that the second independent review found."""

import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from desktop_cleaner import cleanup, journal as journals, ops
from desktop_cleaner.cleanup import Refusal, build_jobs, finish_cleanup, pending, undo_last, undoable
from desktop_cleaner.journal import Journal, JournalError
from desktop_cleaner.remember import Memory
from desktop_cleaner.review import Review
from desktop_cleaner.settings import check_places
from tests.cleaning import answer, clean, data_folder, look, plan_for
from tests.documents import docx
from tests.world import SEMAPHORES

OLD_REPORT = docx("Sprawozdanie: wątki", "Wersja robocza")
NEW_REPORT = docx("Sprawozdanie: wątki", "Nowe")


class Crash(BaseException):
    pass


@pytest.fixture
def world(world):
    return world.with_archive()


def left(summary):
    return {path.name: reason for path, reason in summary.left}


def undo(world):
    return undo_last(world.settings, data_folder(world))


def proposal_for(world, name):
    return next(p for p in plan_for(world).proposals if name in [i.name for i in p.items])


def set_clock(monkeypatch, hours):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(hours=hours)
    monkeypatch.setattr(journals, "datetime", Clock)


# 1. The clock can go back

def test_undo_after_the_clock_went_back(world, monkeypatch):
    set_clock(monkeypatch, 2)
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    clean(world)
    set_clock(monkeypatch, 0)
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    clean(world)
    assert [p.name for p in undo(world).restored] == ["SO_Lab8.txt"]
    assert not (world.desktop / "semafory.pdf").exists()


def test_crash_after_the_clock_went_back(world, monkeypatch):
    set_clock(monkeypatch, 2)
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    clean(world)
    set_clock(monkeypatch, 0)
    world.put(world.desktop, {"SO_Lab8.txt": "so"})

    def crash():
        raise Crash

    with monkeypatch.context() as patch, pytest.raises(Crash):
        patch.setattr(ops, "checkpoint", crash)
        clean(world)
    assert pending(data_folder(world)) is not None


# 2. The owner's own program is not an installer

@pytest.mark.parametrize("program, source", [
    ("setup.exe", "setup.py"), ("myinstaller.exe", "installer.cs"), ("install.exe", "Install.java")])
def test_own_program_called_setup_is_a_question(world, program, source):
    world.put(world.desktop, {program: b"MZ own", source: "own code"})
    assert proposal_for(world, program).question


def test_source_that_is_open_counts_too(world):
    world.put(world.desktop, {"setup.exe": b"MZ own", "setup.py": "own code"})
    handle = os.open(world.desktop / "setup.py", os.O_RDWR)
    try:
        plan = plan_for(world)
        if any(s.path.name == "setup.py" for s in plan.skipped):
            assert next(p for p in plan.proposals if p.items[0].name == "setup.exe").question
        else:
            pytest.fail("the open file was not skipped")
    finally:
        os.close(handle)


def test_installer_beside_other_code_is_still_junk(world):
    world.put(world.desktop, {"ExampleBrowserSetup-1.0.exe": b"MZ", "zadanie.py": "print()"})
    assert not proposal_for(world, "ExampleBrowserSetup-1.0.exe").question


# 3. A place that disappears after the scan

@pytest.mark.parametrize("place", ["vault", "uni"])
def test_missing_place_is_not_created(world, place):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    plan = plan_for(world)
    folder = getattr(world, place)
    folder.rename(world.root / "moved")
    with pytest.raises(Refusal, match="can't be read"):
        clean(world, plan=plan)
    assert not folder.exists() and (world.desktop / "SO_Lab8.txt").exists()


def test_place_that_disappears_during_the_cleanup(world, monkeypatch):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    original = cleanup._Runner._check

    def check(self, job):
        original(self, job)
        world.vault.rename(world.root / "moved")

    monkeypatch.setattr(cleanup._Runner, "_check", check)
    summary = clean(world)
    assert "SO_Lab8.txt" in left(summary) and not world.vault.exists()
    assert (world.desktop / "SO_Lab8.txt").exists()


def test_missing_place_stops_finishing_too(world, monkeypatch):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})

    def crash():
        raise Crash

    with monkeypatch.context() as patch, pytest.raises(Crash):
        patch.setattr(ops, "checkpoint", crash)
        clean(world)
    world.vault.rename(world.root / "moved")
    with pytest.raises(Refusal, match="can't be read"):
        finish_cleanup(world.settings, data_folder(world))
    assert not world.vault.exists() and pending(data_folder(world))


# 4. The safe copy of one file is replaced by another

def test_copy_that_is_being_replaced_is_not_safe(world):
    world.put(world.desktop, {"raport.docx": OLD_REPORT, "sprawozdanie_watki.docx": NEW_REPORT})
    summary = clean(world, {"sprawozdanie_watki.docx": "Replace"})
    assert "replaced" in left(summary)["raport.docx"]
    assert (world.desktop / "raport.docx").exists()


def test_another_copy_is_enough(world):
    world.put(world.uni, {"SO/Lab6/kopia.docx": OLD_REPORT})
    world.put(world.desktop, {"raport.docx": OLD_REPORT, "sprawozdanie_watki.docx": NEW_REPORT})
    assert left(clean(world, {"sprawozdanie_watki.docx": "Replace"})) == {}
    assert (world.settings.leftovers / "raport.docx").exists()


# 6. A journal that can't be written

def failing_write(monkeypatch, on_call, half):
    original, calls = os.fsync, [0]

    def fsync(handle):
        calls[0] += 1
        if calls[0] == on_call:
            if half:
                size = os.fstat(handle).st_size
                os.ftruncate(handle, size - 5)
            raise OSError(28, "No space left on device")
        original(handle)

    monkeypatch.setattr(journals.os, "fsync", fsync)
    return calls


@pytest.mark.parametrize("half", [False, True])
def test_failed_journal_write_leaves_no_trace(tmp_path, monkeypatch, half):
    journal = Journal.create(tmp_path, {"jobs": []})
    journal.begin(0, "copy", target="a")
    with monkeypatch.context() as patch:
        failing_write(patch, 1, half)
        with pytest.raises(OSError):
            journal.begin(0, "copy", target="b")
    action = journal.begin(0, "copy", target="c")
    journal.done(action)
    again = Journal.open(journal.file)
    assert [(a["n"], a["target"], a["done"]) for a in again.actions(0)] == [
        (0, "a", False), (1, "c", True)]


def test_journal_that_can_not_be_repaired_stops_the_cleanup(tmp_path, monkeypatch):
    journal = Journal.create(tmp_path, {"jobs": []})

    def refuse(handle):
        raise OSError(5, "I/O error")

    with monkeypatch.context() as patch:
        patch.setattr(journals.os, "fsync", refuse)
        with pytest.raises(JournalError):
            journal.begin(0, "copy", target="a")
    with pytest.raises(JournalError):
        journal.begin(0, "copy", target="b")


@pytest.mark.parametrize("half", [False, True])
@pytest.mark.parametrize("on_call", range(2, 14, 2))
def test_undo_is_exact_after_a_failed_journal_write(world, monkeypatch, on_call, half):
    world.put(world.desktop, {"SO_Lab8 a.txt": "a!", "SO_Lab8 b.txt": "b!"})
    before, plan = look(world)[0], plan_for(world)
    with monkeypatch.context() as patch:
        failing_write(patch, on_call, half)
        try:
            clean(world, plan=plan)
        except (OSError, JournalError):
            pass
    if Journal.latest(data_folder(world) / "journal") and undoable(data_folder(world)):
        assert undo(world).problems == []
    assert look(world)[0] == before


# 7-9

def test_empty_zip_becomes_a_leftover(world):
    import io
    import zipfile
    data = io.BytesIO()
    zipfile.ZipFile(data, "w").close()
    world.put(world.desktop, {"pusty.zip": data.getvalue()})
    assert left(clean(world)) == {}
    assert (world.settings.leftovers / "pusty.zip").exists()


def test_repeated_undo_removes_the_folder_too(world):
    world.put(world.desktop, {"SO_Lab10_kolejki.txt": "a!"})
    before = look(world)[0]
    clean(world)
    copy = world.vault / "SO/Lab 10 - kolejki/SO_Lab10_kolejki.txt"
    handle = os.open(copy, os.O_RDWR)
    try:
        assert undo(world).problems
    finally:
        os.close(handle)
    assert undo(world).problems == []
    assert look(world)[0] == before


def test_cleanup_that_moved_nothing_does_not_take_undo_away(world, monkeypatch):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    clean(world)
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    plan = plan_for(world)
    world.put(world.desktop, {"SO_Lab8.txt": "changed"})
    assert left(clean(world, plan=plan))
    assert undoable(data_folder(world))
    assert [p.name for p in undo(world).restored] == ["semafory.pdf"]
    assert undoable(data_folder(world)) is None


def test_interrupted_undo_behind_an_empty_cleanup_is_noticed(world, monkeypatch):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    clean(world)
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    plan = plan_for(world)
    world.put(world.desktop, {"SO_Lab8.txt": "changed"})
    clean(world, plan=plan)

    def crash():
        raise Crash

    with monkeypatch.context() as patch, pytest.raises(Crash):
        patch.setattr(ops, "checkpoint", crash)
        undo(world)
    assert pending(data_folder(world)) is not None


# 10, 11, 17, 18. Labs

PROJECT = {"SO_Lab10 projekt/a.uvproj": "<P/>", "SO_Lab10 projekt/main.c": "int nowe10;"}


def lab_ten(review):
    return [c for c in review.cards if c.proposal.new_folder]


def test_new_lab_gets_one_folder(world):
    world.put(world.desktop, PROJECT | {"SO_Lab10_kolejki.txt": "a!"})
    review = Review(plan_for(world), world.settings)
    project, files = lab_ten(review)
    assert project.proposal.new_folder == files.proposal.new_folder
    project.choose(0)
    files.choose(0)
    files.rename_folder("Lab 10 - IPC")
    assert project.folder_name == "Lab 10 - IPC"
    cleanup.run_cleanup(build_jobs(review.plan, review.choices(), world.settings), world.settings,
                        data_folder(world))
    folders = [p.name for p in (world.vault / "SO").iterdir() if p.name.startswith("Lab 10")]
    assert folders == ["Lab 10 - IPC"]


def test_new_vault_folder_is_always_asked_about(world, tmp_path):
    memory = Memory(tmp_path / "answers.json")
    world.put(world.desktop, {"SO_Lab10_x.txt": "x!"})
    card, = Review(plan_for(world), world.settings, memory).cards
    card.choose(0)
    memory.add(card.proposal, card.options[0])
    (world.desktop / "SO_Lab10_x.txt").unlink()
    world.put(world.desktop, {"SO_Lab11_x.txt": "y!"})
    review = Review(plan_for(world), world.settings, memory)
    assert len(review.questions) == 1 and review.questions[0].recommended == 0


@pytest.mark.parametrize("name", [".trash", ".git", ".notes"])
def test_hidden_folder_name_is_refused(world, name):
    world.put(world.desktop, {"SO_Lab10_x.txt": "x!"})
    card, = Review(plan_for(world), world.settings).cards
    card.choose(0)
    card.rename_folder(name)
    assert "dot" in card.problem


def test_project_with_two_vault_labs_asks_which_one(world):
    world.put(world.vault, {"SO/Lab 8 - inne/x.c": "int x;"})
    world.put(world.desktop, {"SO_Lab8 projekt/a.uvproj": "<P/>", "SO_Lab8 projekt/main.c": "int n;"})
    places = [str(o.targets[0].members[0][1]) for o in proposal_for(world, "SO_Lab8 projekt").options
              if o.targets[0].members]
    assert len(places) == 2 and "Lab 8 - inne" in "".join(places) and "muteksy" in "".join(places)


# 12, 13. Places

@pytest.mark.parametrize("place", ["vault", "uni"])
def test_personal_folder_inside_the_archive_is_refused(world, place):
    world.settings.personal = getattr(world, place) / "Personal"
    assert any("Personal folder" in p for p in check_places(world.settings))


def test_leftovers_folder_that_is_a_link(world):
    elsewhere = world.root / "elsewhere"
    elsewhere.mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(world.settings.leftovers), str(elsewhere)],
                   check=True, capture_output=True)
    assert any("link" in p for p in check_places(world.settings))


# 14. Undo

def test_undo_mentions_a_vault_copy_that_was_moved(world):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    clean(world)
    copy = world.vault / "SO/Lab 8 - muteksy/SO_Lab8.txt"
    copy.rename(world.vault / "SO/przeniesiony.txt")
    summary = undo(world)
    assert (world.desktop / "SO_Lab8.txt").exists()
    assert [(p, "no longer" in why) for p, why in summary.problems] == [(copy, True)]
    assert undoable(data_folder(world)) is None      # trying again would change nothing


# 5, 16. What the review says is what happens

def test_two_edited_names_in_the_personal_folder(world):
    world.put(world.desktop, {"IMG_1.jpg": b"1!", "IMG_2.jpg": b"2!"})
    review = Review(plan_for(world), world.settings)
    for card in review.cards:
        card.choose(0)
        card.rename("rower.jpg")
    assert "same name" in review.problem(review.cards[0]) and not review.can_clean


def test_only_one_file_can_replace_a_vault_file(world):
    world.put(world.desktop, {"sprawozdanie_watki.docx": NEW_REPORT})
    world.put(world.desktop, {"sprawozdanie watki.docx": docx("Sprawozdanie: wątki", "Inne")},
              age_days=1)
    review = Review(plan_for(world), world.settings)
    for card in review.cards:
        card.choose([o.label for o in card.options].index("Replace"))
    notes = {c.proposal.items[0].name: review.note(c) for c in review.cards}
    assert "newer" in notes["sprawozdanie watki.docx"] and not notes["sprawozdanie_watki.docx"]
    assert review.can_clean and review.moving == 1


# Found by repeating the reviewer's random crashes

@pytest.mark.parametrize("step", ["cleanup", "undo"])
def test_edit_inside_an_unfinished_copy_is_kept(world, monkeypatch, step):
    """After a crash the owner may open the app's half-made folder and work in it."""
    monkeypatch.setattr(ops, "same_drive", lambda a, b: False)
    world.put(world.desktop, {"wakacje/a.txt": "a" * 50, "wakacje/b.txt": "b" * 50})

    def crash_with_a_half_made_folder():
        for part in world.root.rglob("~dc-*.part"):
            if (part / "a.txt").exists():
                raise Crash

    def crashing(action):
        with monkeypatch.context() as patch, pytest.raises(Crash):
            patch.setattr(ops, "checkpoint", crash_with_a_half_made_folder)
            action()

    if step == "cleanup":
        crashing(lambda: clean(world, {"wakacje": "Personal folder"}))
    else:
        clean(world, {"wakacje": "Personal folder"})
        crashing(lambda: undo(world))
    half, = [p for p in world.root.rglob("~dc-*.part") if p.is_dir()]
    (half / "a.txt").write_text("an hour of work")
    undo(world)
    texts = [p.read_bytes() for p in world.root.rglob("*") if p.is_file()]
    assert b"an hour of work" in texts
    assert (world.desktop / "wakacje/a.txt").read_text() == "a" * 50
