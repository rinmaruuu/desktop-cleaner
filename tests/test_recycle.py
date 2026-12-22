import os
import shutil

import pytest

from desktop_cleaner import recycle, winfs
from desktop_cleaner.cleanup import Refusal, undo_last
from desktop_cleaner.recycle import Bin, send_leftovers
from tests.cleaning import clean, data_folder
from tests.world import SEMAPHORES


@pytest.fixture
def bin_folder(tmp_path, monkeypatch):
    """A pretend bin with room for 1000 bytes."""
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setattr(recycle, "send2trash", lambda path: shutil.move(path, folder))
    monkeypatch.setattr(recycle, "bin_for", lambda path: Bin(capacity=1000, used=100))
    return folder


@pytest.fixture
def leftovers(world):
    world.put(world.settings.leftovers, {"a.txt": "a", "folder/b.txt": "b"})
    return world.settings.leftovers


def send(world):
    return send_leftovers(world.settings, data_folder(world))


def test_everything_is_sent_and_the_folder_stays(world, leftovers, bin_folder):
    result = send(world)
    assert sorted(p.name for p in result.sent) == ["a.txt", "folder"] and result.left == []
    assert sorted(os.listdir(bin_folder)) == ["a.txt", "folder"]
    assert os.listdir(leftovers) == []


@pytest.mark.parametrize("bin, word", [
    (None, "Recycle Bin"),
    (Bin(capacity=1000, used=0, deletes_at_once=True), "turned off"),
    (Bin(capacity=1, used=0), "big"),
    (Bin(capacity=1000, used=999), "room"),
])
def test_refuses_when_windows_would_delete(world, leftovers, bin_folder, monkeypatch, bin, word):
    monkeypatch.setattr(recycle, "bin_for", lambda path: bin)
    with pytest.raises(Refusal, match=word):
        send(world)
    assert sorted(os.listdir(leftovers)) == ["a.txt", "folder"] and os.listdir(bin_folder) == []


def test_path_too_long_for_the_bin(world, leftovers, bin_folder):
    deep = leftovers.joinpath("deep", *["a very long folder name " + str(i) for i in range(11)])
    os.makedirs(winfs.long(deep))
    with open(winfs.long(deep / "x.txt"), "w") as file:
        file.write("x")
    result = send(world)
    assert [(p.name, "long" in reason) for p, reason in result.left] == [("deep", True)]
    assert os.path.exists(winfs.long(deep / "x.txt"))


def test_link_is_not_sent(world, leftovers, bin_folder):
    import _winapi
    _winapi.CreateJunction(str(world.vault), str(leftovers / "folder" / "link"))
    result = send(world)
    assert [p.name for p, _ in result.left] == ["folder"]
    assert [p.name for p in result.sent] == ["a.txt"]


def test_one_failure_does_not_stop_the_rest(world, leftovers, bin_folder, monkeypatch):
    def fail(path):
        if path.endswith("a.txt"):
            raise PermissionError(13, "Access is denied")
        shutil.move(path, bin_folder)

    monkeypatch.setattr(recycle, "send2trash", fail)
    result = send(world)
    assert [p.name for p, _ in result.left] == ["a.txt"] and (leftovers / "a.txt").exists()
    assert [p.name for p in result.sent] == ["folder"]


def test_silent_failure_is_noticed(world, leftovers, bin_folder, monkeypatch):
    monkeypatch.setattr(recycle, "send2trash", lambda path: None)
    assert send(world).sent == []


def test_no_leftovers(world, bin_folder):
    result = send(world)
    assert result.sent == result.left == []


def test_leftovers_folder_that_is_a_link_is_refused(world, bin_folder):
    import _winapi
    _winapi.CreateJunction(str(world.vault), str(world.settings.leftovers))
    world.put(world.vault, {"important.txt": "x"})
    with pytest.raises(Refusal):
        send(world)
    assert (world.vault / "important.txt").exists()


def test_undo_restores_the_rest_and_lists_what_was_recycled(world, bin_folder):
    world.with_archive()
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES, "SO_Lab8.txt": "a"})
    clean(world)
    send(world)
    result = undo_last(world.settings, data_folder(world))
    assert [p.name for p, _ in result.problems] == ["semafory.pdf"]
    assert (world.desktop / "SO_Lab8.txt").exists()


def test_real_bin_is_only_asked_for_its_size(tmp_path):
    found = recycle.bin_for(tmp_path)
    assert found is None or (found.capacity > 0 and found.used >= 0)


def test_drive_without_a_bin():
    from pathlib import Path
    assert recycle.bin_for(Path("Q:/x")) is None
