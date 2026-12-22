import os
from pathlib import Path

import pytest

from desktop_cleaner import ops, winfs
from desktop_cleaner.ops import Refused, content_of


@pytest.fixture(params=["same drive", "another drive"])
def drive(request, monkeypatch):
    if request.param == "another drive":
        monkeypatch.setattr(ops, "same_drive", lambda a, b: False)
    return request.param


@pytest.fixture
def file(tmp_path):
    path = tmp_path / "from" / "wątki żółć.docx"
    path.parent.mkdir()
    path.write_bytes(b"content")
    os.utime(path, (1_700_000_000,) * 2)
    (tmp_path / "to").mkdir()
    return path


def everything(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): p.read_bytes() if p.is_file() else None
            for p in folder.rglob("*")}


def test_copy_keeps_the_source_and_the_time(file, tmp_path):
    target = tmp_path / "to" / file.name
    ops.copy(file, target, content_of(file), "temp")
    assert target.read_bytes() == file.read_bytes() == b"content"
    assert target.stat().st_mtime == 1_700_000_000
    assert everything(tmp_path / "to") == {file.name: b"content"}


def test_copy_never_overwrites(file, tmp_path):
    target = tmp_path / "to" / file.name
    target.write_bytes(b"other")
    with pytest.raises(Refused, match="already"):
        ops.copy(file, target, content_of(file), "temp")
    assert everything(tmp_path / "to") == {file.name: b"other"}


def test_copy_that_appears_during_copying_is_not_overwritten(file, tmp_path, monkeypatch):
    target = tmp_path / "to" / file.name
    original = ops.file_sha

    def slow_check(path):
        target.write_bytes(b"other")
        return original(path)

    monkeypatch.setattr(ops, "file_sha", slow_check)
    with pytest.raises(Refused, match="already"):
        ops.copy(file, target, original(file), "temp")
    assert everything(tmp_path / "to") == {file.name: b"other"}


def test_wrong_copy_is_noticed_and_not_kept(file, tmp_path):
    with pytest.raises(Refused, match="changed"):
        ops.copy(file, tmp_path / "to" / "x", "0" * 64, "temp")
    assert everything(tmp_path / "to") == {}
    assert file.read_bytes() == b"content"


def test_full_disk_leaves_no_half_copy(file, tmp_path, monkeypatch):
    def full(source, target, *_):
        target.write(b"con")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(ops.shutil, "copyfileobj", full)
    with pytest.raises(OSError):
        ops.copy(file, tmp_path / "to" / "x", content_of(file), "temp")
    assert everything(tmp_path / "to") == {}


def test_move_file(file, tmp_path, drive):
    target = tmp_path / "to" / "nowa nazwa.docx"
    ops.move(file, target, content_of(file), "temp")
    assert not file.exists()
    assert everything(tmp_path / "to") == {"nowa nazwa.docx": b"content"}
    assert target.stat().st_mtime == 1_700_000_000


def test_move_never_overwrites(file, tmp_path, drive):
    target = tmp_path / "to" / file.name
    target.write_bytes(b"other")
    with pytest.raises(Refused, match="already"):
        ops.move(file, target, content_of(file), "temp")
    assert file.read_bytes() == b"content" and target.read_bytes() == b"other"


def test_move_read_only_file(file, tmp_path, drive):
    os.chmod(file, 0o444)
    ops.move(file, tmp_path / "to" / "x", content_of(file), "temp")
    assert not file.exists() and (tmp_path / "to" / "x").read_bytes() == b"content"
    os.chmod(tmp_path / "to" / "x", 0o666)


def test_source_that_changes_while_moving_between_drives_is_kept(file, tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "same_drive", lambda a, b: False)
    original = ops.copy

    def copy(source, target, *rest):
        original(source, target, *rest)
        Path(winfs.plain(source)).write_bytes(b"edited meanwhile")

    monkeypatch.setattr(ops, "copy", copy)
    with pytest.raises(Refused, match="changed"):
        ops.move(file, tmp_path / "to" / "x", content_of(file), "temp")
    assert file.read_bytes() == b"edited meanwhile"


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "from" / "Zad1"
    for name, data in {"main.cpp": b"a", "obrazy/żółć.png": b"b", "desktop.ini": b"c"}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    (root / "pusty").mkdir()
    (tmp_path / "to").mkdir()
    return root


def test_move_folder(folder, tmp_path, drive):
    before = everything(folder)
    ops.move(folder, tmp_path / "to" / "Zad1", content_of(folder), "temp")
    assert not folder.exists()
    assert everything(tmp_path / "to" / "Zad1") == before
    assert os.listdir(tmp_path / "to") == ["Zad1"]


def test_move_folder_never_merges(folder, tmp_path, drive):
    (tmp_path / "to" / "Zad1").mkdir()
    before = everything(tmp_path)
    with pytest.raises(Refused, match="already"):
        ops.move(folder, tmp_path / "to" / "Zad1", content_of(folder), "temp")
    assert everything(tmp_path) == before


def test_file_added_to_a_folder_while_moving_between_drives_is_kept(folder, tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "same_drive", lambda a, b: False)
    content = content_of(folder)
    (folder / "nowy.txt").write_bytes(b"new")
    with pytest.raises(Refused, match="changed"):
        ops.move(folder, tmp_path / "to" / "Zad1", content, "temp")
    assert (folder / "nowy.txt").read_bytes() == b"new" and (folder / "main.cpp").exists()


def test_content_sees_every_change(folder):
    before = content_of(folder)
    (folder / "main.cpp").write_bytes(b"x")
    assert content_of(folder) != before
    (folder / "main.cpp").write_bytes(b"a")
    assert content_of(folder) == before
    (folder / "pusty").rmdir()
    assert content_of(folder) != before


def test_link_inside_a_folder_is_refused(folder, tmp_path):
    import _winapi
    _winapi.CreateJunction(str(tmp_path / "to"), str(folder / "link"))
    with pytest.raises(Refused, match="link"):
        content_of(folder)


def test_long_paths(tmp_path, drive):
    root = tmp_path / "from"
    deep = root.joinpath(*["a very long folder name " + str(i) for i in range(11)])
    os.makedirs(winfs.long(deep))
    Path(winfs.long(deep / "x.txt")).write_bytes(b"x")
    ops.move(root, tmp_path / "to", content_of(root), "temp")
    assert Path(winfs.long(tmp_path / "to" / deep.relative_to(root) / "x.txt")).read_bytes() == b"x"


def test_drives_are_compared(tmp_path):
    assert ops.same_drive(tmp_path / "a", tmp_path / "b" / "c")
    assert not ops.same_drive(Path("C:/a"), Path("Q:/b"))


def test_copy_is_flushed_to_the_disk(file, tmp_path, flushed):
    ops.copy(file, tmp_path / "to" / "x", content_of(file), "temp")
    assert len(flushed) == 1
