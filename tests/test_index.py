import os
from pathlib import Path

import pytest

from desktop_cleaner import hashing
from desktop_cleaner.hashing import Cache, text_digest
from desktop_cleaner.index import CopyIndex


@pytest.fixture
def cache(tmp_path):
    with Cache(tmp_path / "data" / "cache.db") as cache:
        yield cache


def write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_index_finds_an_identical_copy_under_another_name(tmp_path, cache):
    copy = write(tmp_path / "vault" / "SO" / "Lab 6 - wątki" / "zadanie.pdf", b"same")
    index = CopyIndex.build({"vault": tmp_path / "vault"}, cache)
    file = write(tmp_path / "x.pdf", b"same")
    assert [c.path for c in index.identical(cache.hashes(file).sha)] == [copy]
    assert index.identical(cache.hashes(write(tmp_path / "y.pdf", b"other")).sha) == []


def test_git_obsidian_and_trash_are_skipped(tmp_path, cache):
    for folder in (".git", ".obsidian", ".trash"):
        write(tmp_path / "vault" / folder / "x.pdf", b"same")
    assert CopyIndex.build({"vault": tmp_path / "vault"}, cache).files == []


def test_line_endings_do_not_matter_for_text(tmp_path, cache):
    copy = write(tmp_path / "vault" / "main.cpp", b"int a;\r\nint b;\r\n")
    index = CopyIndex.build({"vault": tmp_path / "vault"}, cache)
    hashes = cache.hashes(write(tmp_path / "main.cpp", b"int a;\nint b;\n"))
    assert index.identical(hashes.sha) == []
    assert [c.path for c in index.same_text(hashes.text_sha)] == [copy]


@pytest.mark.parametrize("name", ["skrypt.sh", "photo.png", "report.docx", "unknown"])
def test_line_endings_matter_for_shell_scripts_and_binary_files(name):
    assert text_digest(name, b"a\r\nb") is None


def test_only_crlf_is_normalized():
    assert text_digest("a.txt", b"a\r\nb") == text_digest("a.txt", b"a\nb")
    assert text_digest("a.txt", b"a\rb") != text_digest("a.txt", b"a\nb")
    assert text_digest("a.txt", b"a b") != text_digest("a.txt", b"a  b")


def test_utf16_text_is_not_normalized():
    # In UTF-16 the bytes 0D 0A can be half of two different characters.
    assert text_digest("a.txt", "a\r\nb".encode("utf-16")) is None


def test_second_scan_reads_only_changed_files(tmp_path, cache, monkeypatch):
    first = write(tmp_path / "vault" / "a.txt", b"a")
    second = write(tmp_path / "vault" / "b.txt", b"b")
    CopyIndex.build({"vault": tmp_path / "vault"}, cache)

    read = []
    original = hashing.compute
    monkeypatch.setattr(hashing, "compute", lambda p: read.append(Path(p).name) or original(p))
    CopyIndex.build({"vault": tmp_path / "vault"}, cache)
    assert read == []

    write(second, b"changed")
    index = CopyIndex.build({"vault": tmp_path / "vault"}, cache)
    assert read == ["b.txt"]
    assert index.identical(cache.hashes(second).sha)
    assert first.exists()


def test_cache_survives_a_restart_and_a_damaged_file(tmp_path, monkeypatch):
    file = write(tmp_path / "a.txt", b"a")
    with Cache(tmp_path / "cache.db") as cache:
        expected = cache.hashes(file)
    with monkeypatch.context() as patch:
        patch.setattr(hashing, "compute", None)
        with Cache(tmp_path / "cache.db") as cache:
            assert cache.hashes(file) == expected
    (tmp_path / "cache.db").write_bytes(b"not a database" * 100)
    with Cache(tmp_path / "cache.db") as cache:
        assert cache.hashes(file) == expected


def test_unreadable_file_is_reported_not_treated_as_a_copy(tmp_path, cache, monkeypatch):
    bad = write(tmp_path / "vault" / "bad.pdf", b"x")
    write(tmp_path / "vault" / "good.pdf", b"y")
    original = hashing.compute

    def compute(path):
        if Path(path).name == "bad.pdf":
            raise PermissionError(13, "denied")
        return original(path)

    monkeypatch.setattr(hashing, "compute", compute)
    index = CopyIndex.build({"vault": tmp_path / "vault"}, cache)
    assert [f.path.name for f in index.files] == ["good.pdf"]
    assert index.unreadable == [bad]


def test_links_to_other_folders_are_not_followed(tmp_path, cache):
    write(tmp_path / "elsewhere" / "x.pdf", b"x")
    (tmp_path / "vault").mkdir()
    import _winapi
    _winapi.CreateJunction(str(tmp_path / "elsewhere"), str(tmp_path / "vault" / "link"))
    assert CopyIndex.build({"vault": tmp_path / "vault"}, cache).files == []


def test_copy_remembers_its_place(tmp_path, cache):
    write(tmp_path / "vault" / "a.pdf", b"x")
    write(tmp_path / "Desktop" / "UNI" / "a.pdf", b"x")
    index = CopyIndex.build(
        {"vault": tmp_path / "vault", "uni": tmp_path / "Desktop" / "UNI"}, cache)
    assert {c.place for c in index.identical(index.files[0].hashes.sha)} == {"vault", "uni"}


def test_long_paths_are_indexed(tmp_path, cache):
    from desktop_cleaner import winfs
    deep = tmp_path.joinpath("vault", *["a very long folder name żółć " + str(i) for i in range(10)])
    os.makedirs(winfs.long(deep))
    Path(winfs.long(deep / "x.pdf")).write_bytes(b"x")
    index = CopyIndex.build({"vault": tmp_path / "vault"}, cache)
    assert [f.path for f in index.files] == [deep / "x.pdf"]
