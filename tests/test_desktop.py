import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from desktop_cleaner import desktop as desktop_module
from desktop_cleaner.desktop import scan_desktop
from desktop_cleaner.hashing import Cache
from desktop_cleaner.settings import Settings
from tests.documents import archive


@pytest.fixture
def settings(tmp_path):
    (tmp_path / "Desktop" / "UNI").mkdir(parents=True)
    (tmp_path / "Vault" / "SO").mkdir(parents=True)
    return Settings(vault=tmp_path / "Vault", desktop=tmp_path / "Desktop",
                    personal=tmp_path / "Personal")


@pytest.fixture
def scan(settings, tmp_path):
    with Cache(tmp_path / "cache.db") as cache:
        yield lambda: scan_desktop(settings, cache)


@pytest.fixture
def lock():
    """Opens a file in another process, the way Word would."""
    processes = []

    def start(path: Path):
        process = subprocess.Popen(
            [sys.executable, "-c",
             "import sys; f = open(sys.argv[1], 'rb'); print('open', flush=True); sys.stdin.read()",
             str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        assert process.stdout.readline().strip() == "open"
        processes.append(process)

    yield start
    for process in processes:
        process.communicate("")


def put(folder: Path, name: str, data: bytes = b"data") -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def names(entries):
    return [e.path.name for e in entries]


def test_protected_entries_are_left_out(settings, scan):
    for name in ("desktop.ini", "Desktop.INI", "App.lnk", "Page.URL", "~$raport.docx", "raport.docx",
                 "UNI/SO/x.pdf", "_do_usuniecia/old.pdf"):
        put(settings.desktop, name)
    result = scan()
    assert names(result.items) == ["raport.docx"]
    assert result.skipped == []


def test_open_file_is_skipped_and_listed(settings, scan, lock):
    lock(put(settings.desktop, "raport.docx"))
    put(settings.desktop, "zadanie.pdf")
    result = scan()
    assert names(result.items) == ["zadanie.pdf"]
    assert names(result.skipped) == ["raport.docx"]
    assert "open" in result.skipped[0].reason


def test_folder_with_an_open_file_is_skipped_as_a_whole(settings, scan, lock):
    put(settings.desktop, "Zad1/a.txt")
    lock(put(settings.desktop, "Zad1/sub/b.txt"))
    result = scan()
    assert result.items == []
    assert names(result.skipped) == ["Zad1"]
    assert "b.txt" in result.skipped[0].reason


def test_folder_members(settings, scan):
    put(settings.desktop, "Zad1/main.cpp", b"int a;")
    put(settings.desktop, "Zad1/obrazy/żółć.png")
    put(settings.desktop, "Zad1/desktop.ini")
    item, = scan().items
    assert item.kind == "folder" and not item.project
    assert [m.name for m in item.members()] == ["main.cpp", "obrazy/żółć.png"]
    assert not item.has_shortcut


def test_shortcut_inside_a_folder_is_noticed(settings, scan):
    put(settings.desktop, "Zad1/App.lnk")
    item, = scan().items
    assert item.has_shortcut and item.members() == []


def test_zip_members_are_hashed_like_files(settings, scan):
    put(settings.desktop, "main.cpp", b"int a;\r\n")
    put(settings.desktop, "PO.zip", archive({"Zad1/": "", "Zad1/main.cpp": b"int a;\n"}))
    archive_item, file = sorted(scan().items, key=lambda i: i.kind, reverse=True)
    member, = archive_item.members()
    assert member.name == "Zad1/main.cpp"
    assert member.hashes.text_sha == file.hashes.text_sha
    assert archive_item.read(member) == b"int a;\n"


def test_zip_inside_a_folder_is_opened_but_not_one_inside_a_zip(settings, scan):
    inner = archive({"deep.txt": "x"})
    put(settings.desktop, "Zad1/a.zip", archive({"b.txt": "x", "c.zip": inner}))
    item, = scan().items
    assert [m.name for m in item.members()] == ["a.zip/b.txt", "a.zip/c.zip"]


def encrypted_zip() -> bytes:
    data = bytearray(archive({"a.txt": "secret"}))
    data[6] |= 1                                    # local header flag
    data[data.index(b"PK\x01\x02") + 8] |= 1        # central directory flag
    return bytes(data)


@pytest.mark.parametrize("data", [
    b"not a zip", archive({"a.txt": "x" * 5000})[:-30], encrypted_zip(),
])
def test_unreadable_zip_is_a_problem_not_a_crash(settings, scan, data):
    put(settings.desktop, "a.zip", data)
    item, = scan().items
    assert item.members() == []
    assert item.problem


def test_damaged_zip_inside_a_folder_is_a_problem_of_the_folder(settings, scan):
    put(settings.desktop, "Zad1/a.zip", b"not a zip")
    item, = scan().items
    assert [m.name for m in item.members()] == ["a.zip"]
    assert "a.zip" in item.problem


def test_zip_bomb_is_not_unpacked(settings, scan, monkeypatch):
    monkeypatch.setattr(desktop_module, "MAX_UNPACKED", 1000)
    put(settings.desktop, "a.zip", archive({"a.txt": "x" * 5000}))
    item, = scan().items
    assert "too big" in (item.members(), item.problem)[1]


@pytest.mark.parametrize("name", ["main.uvproj", "schemat.pdsprj", ".vscode/tasks.json"])
def test_project_folder(settings, scan, name):
    put(settings.desktop, f"LAB3/{name}")
    item, = scan().items
    assert item.project


def test_links_are_skipped_and_never_followed(settings, scan, tmp_path):
    import _winapi
    put(tmp_path / "elsewhere", "x.pdf")
    _winapi.CreateJunction(str(tmp_path / "elsewhere"), str(settings.desktop / "link"))
    (settings.desktop / "Zad1").mkdir()
    _winapi.CreateJunction(str(tmp_path / "elsewhere"), str(settings.desktop / "Zad1" / "link"))
    result = scan()
    assert result.items == []
    assert sorted(names(result.skipped)) == ["Zad1", "link"]


def test_cloud_only_file_is_skipped(settings, scan):
    put(settings.desktop, "a.pdf")
    subprocess.run(["attrib", "+O", str(settings.desktop / "a.pdf")], check=True)
    result = scan()
    assert result.items == [] and "cloud" in result.skipped[0].reason


def test_long_paths_inside_a_folder(settings, scan):
    from desktop_cleaner import winfs
    import os
    deep = settings.desktop.joinpath("Zad1", *["a very long folder name " + str(i) for i in range(11)])
    os.makedirs(winfs.long(deep))
    Path(winfs.long(deep / "x.txt")).write_bytes(b"x")
    item, = scan().items
    assert item.members()[0].name.endswith("/x.txt")


def test_zip_is_only_unpacked_when_needed(settings, scan, monkeypatch):
    put(settings.desktop, "a.zip", archive({"a.txt": "x"}))
    monkeypatch.setattr(zipfile, "ZipFile", None)
    assert names(scan().items) == ["a.zip"]
