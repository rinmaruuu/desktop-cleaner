"""Stops the app at every change on disk, then finishes or undoes what was started."""

import itertools
import os

import pytest

from desktop_cleaner import journal as journal_module
from desktop_cleaner import ops
from desktop_cleaner.cleanup import build_jobs, finish_cleanup, pending, run_cleanup, undo_last
from desktop_cleaner.journal import Journal
from desktop_cleaner.settings import Subject
from tests.cleaning import answer, contents, data_folder, owner_files, plan_for
from tests.documents import docx
from tests.world import SO_NOTE

PARTS = 4       # the steps are shared between this many tests, so that they can run in parallel


class Crash(BaseException):
    pass


@pytest.fixture
def small(world):
    """One item of every kind, in a vault small enough to repeat hundreds of times."""
    world.settings.subjects = [Subject("SO")]
    world.put(world.vault, {
        "SO/SO.md": SO_NOTE, "SO/Lab 7 - sygnały/a.c": "a",
        "SO/Lab 8 - muteksy/raport_muteksy.docx": docx("Stary"), "SO/Lab 9 - semafory/s.pdf": b"s",
    }, age_days=20)
    world.put(world.desktop, {
        "SO_Lab9_żółć.txt": "to the vault and UNI",
        "raport_muteksy.docx": docx("Nowy"),
        "s.pdf": b"s",
        "wakacje/a.jpg": b"a", "wakacje/b/c.jpg": b"c",
    })
    (world.desktop / "wakacje" / "pusty").mkdir()
    return world


@pytest.fixture(params=["same drive", "another drive"])
def drives(request, monkeypatch):
    if request.param == "another drive":
        monkeypatch.setattr(ops, "same_drive", lambda a, b: False)


@pytest.fixture
def crash_at(monkeypatch):
    """Counts every checkpoint and every journal line, before and after it is written."""
    state = {"left": None}

    def step():
        if state["left"] is not None:
            state["left"] -= 1
            if state["left"] < 0:
                raise Crash

    original = journal_module.Journal._write

    def write(self, record):
        step()
        original(self, record)
        step()

    monkeypatch.setattr(ops, "checkpoint", step)
    monkeypatch.setattr(os, "fsync", lambda file: None)     # matters only when the power goes
    monkeypatch.setattr(journal_module.Journal, "_write", write)

    def set_step(number):
        state["left"] = number

    return set_step


def attempt(crash_at, number, action) -> bool:
    """Returns whether the app crashed."""
    crash_at(number)
    try:
        action()
        return False
    except Crash:
        return True
    finally:
        crash_at(None)


def reset(world, saved, root):
    import shutil
    shutil.rmtree(world.root)
    shutil.copytree(root / saved, world.root)


def without_note_time(files):
    """An edited note has the time of its edit, which differs from run to run."""
    return {path: state[0] if state and path.endswith("SO.md") else state
            for path, state in files.items()}


def no_temporary_files(world):
    return not [p for p in world.root.rglob("~dc-*")]


@pytest.mark.parametrize("part", range(PARTS))
@pytest.mark.parametrize("ending", ["undo", "finish and undo", "undo interrupted"])
def test_crash_at_every_step(small, drives, crash_at, tmp_path, part, ending):
    import shutil
    world, data = small, data_folder(small)
    plan = plan_for(world)
    jobs = build_jobs(plan, answer(plan, {
        "wakacje": "Personal folder", "raport_muteksy.docx": "Replace"}), world.settings)
    assert len(jobs.jobs) == 4
    before, all_contents = owner_files(world), contents(world.root)
    shutil.copytree(world.root, tmp_path / "saved")

    run_cleanup(jobs, world.settings, data)
    finished = without_note_time(owner_files(world))
    assert finished != before

    crashes = 0
    for number in itertools.count(part, PARTS):
        reset(world, "saved", tmp_path)
        if not attempt(crash_at, number, lambda: run_cleanup(jobs, world.settings, data)):
            break
        crashes += 1
        assert all_contents <= contents(world.root), f"content lost at step {number}"
        if not list(data.glob("journal/*.jsonl")) or Journal.latest(data / "journal") is None:
            assert owner_files(world) == before
            continue
        if pending(data) is None:       # stopped after the very last line
            assert without_note_time(owner_files(world)) == finished
            if ending.startswith("finish"):
                continue
        if ending.startswith("finish"):
            summary = finish_cleanup(world.settings, data)
            assert without_note_time(owner_files(world)) == finished, f"not finished after step {number}"
            assert len(summary.moved) == 4
            assert no_temporary_files(world) and pending(data) is None
            assert all_contents <= contents(world.root)
        if ending == "undo interrupted":
            again = number * 7 % 40
            attempt(crash_at, again, lambda: undo_last(world.settings, data))
            assert all_contents <= contents(world.root), f"content lost at {number}, {again}"
        if not (ending == "undo interrupted" and pending(data) is None):
            result = undo_last(world.settings, data)
            assert result.problems == [], f"step {number}"
        assert owner_files(world) == before, f"not undone after step {number}"
        assert no_temporary_files(world)
        assert all_contents <= contents(world.root)
        assert pending(data) is None
    assert crashes > 15


def test_there_are_enough_steps(small, crash_at, drives):
    """Guards the test above: every kind of action must be among the steps."""
    plan = plan_for(small)
    jobs = build_jobs(plan, answer(plan, {
        "wakacje": "Personal folder", "raport_muteksy.docx": "Replace"}), small.settings)
    run_cleanup(jobs, small.settings, data_folder(small))
    journal, = (data_folder(small) / "journal").iterdir()
    text = journal.read_text("utf-8")
    for op in ('"op": "copy"', '"op": "move"', '"op": "folder"', '"op": "note"', '"replaced"'):
        assert op in text
    assert os.listdir(small.desktop) != []
