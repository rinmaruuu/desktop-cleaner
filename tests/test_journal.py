import json

import pytest

from desktop_cleaner.journal import Journal, JournalError


@pytest.fixture
def journal(tmp_path):
    return Journal.create(tmp_path / "journal", {"jobs": ["żółć"]})


def test_action_is_on_disk_before_it_is_done(journal):
    action = journal.begin(0, "move", source="a", target="b")
    again = Journal.open(journal.file)
    assert again.header == {"jobs": ["żółć"]}
    assert [(a["op"], a["done"], a["reverted"]) for a in again.actions(0)] == [("move", False, False)]
    journal.done(action)
    assert Journal.open(journal.file).actions(0)[0]["done"]


def test_states_survive_reopening(journal):
    first, second = journal.begin(0, "copy"), journal.begin(1, "copy")
    journal.done(first)
    journal.reverted(first)
    journal.finish_job(1, "is open")
    again = Journal.open(journal.file)
    assert again.actions(0)[0]["reverted"] and not again.actions(1)[0]["reverted"]
    assert again.jobs == {1: "is open"}
    assert not again.ended
    again.mark("ended")
    assert Journal.open(journal.file).ended
    assert second["n"] != first["n"]


@pytest.mark.parametrize("tail", [b'{"begin": {"n": 5, "op"', b"\xc5", b'{"begin": {"n": 5}}'])
def test_half_written_last_line_is_dropped_and_writing_goes_on(journal, tail):
    journal.done(journal.begin(0, "move"))
    with journal.file.open("ab") as file:
        file.write(tail)
    again = Journal.open(journal.file)
    assert len(again.actions(0)) == 1
    again.done(again.begin(0, "copy"))
    assert [a["op"] for a in Journal.open(journal.file).actions(0)] == ["move", "copy"]


def test_damage_in_the_middle_is_an_error(journal):
    journal.begin(0, "move")
    lines = journal.file.read_bytes().splitlines(keepends=True)
    journal.file.write_bytes(lines[0] + b"garbage\n" + lines[1])
    with pytest.raises(JournalError):
        Journal.open(journal.file)


def test_latest(tmp_path, journal):
    folder = tmp_path / "journal"
    assert Journal.latest(folder).file == journal.file
    newer = Journal.create(folder, {"jobs": []})
    assert newer.file != journal.file
    assert Journal.latest(folder).file == newer.file
    assert Journal.latest(tmp_path / "none") is None


def test_journal_that_died_before_its_first_line_is_ignored(tmp_path, journal):
    (tmp_path / "journal" / "99999999-000000-0.jsonl").write_bytes(b'{"header": {"jo')
    assert Journal.latest(tmp_path / "journal").file == journal.file


def test_every_line_is_json(journal):
    journal.done(journal.begin(0, "move", source="ą"))
    assert all(json.loads(x) for x in journal.file.read_text("utf-8").splitlines())


def test_every_line_is_flushed_to_the_disk(journal, flushed):
    before = len(flushed)
    journal.done(journal.begin(0, "move"))
    assert len(flushed) == before + 2
