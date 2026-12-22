import lzma
import os
import zipfile
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from desktop_cleaner import winfs
from desktop_cleaner.hashing import Cache, Hashes, compute, digest
from desktop_cleaner.settings import Settings

MAX_UNPACKED = 4 * 2**30
PROJECT_SUFFIXES = (".uvproj", ".uvprojx", ".pdsprj")
SHORTCUTS = (".lnk", ".url")


@dataclass(frozen=True)
class Member:
    """A file inside a loose folder or a ZIP. `name` uses `/`."""
    name: str
    size: int
    mtime: float
    hashes: Hashes
    archive: str = ""       # the ZIP inside the folder that holds it


@dataclass
class Item:
    """One entry on the Desktop, handled as a whole."""
    path: Path
    kind: str               # "file", "folder" or "zip"
    size: int
    mtime: float
    hashes: Hashes | None = None
    project: bool = False
    has_shortcut: bool = False
    problem: str = ""       # why the contents could not be checked
    _members: list[Member] | None = field(default=None, repr=False)

    @property
    def name(self) -> str:
        return self.path.name

    def members(self) -> list[Member]:
        # A ZIP is unpacked only when asked: usually the whole file already has a copy.
        if self._members is None:
            self._members = []
            if self.kind == "zip":
                try:
                    self._members = _zip_members(self.path)
                except _BadArchive as error:
                    self.problem = str(error)
        return self._members

    def read(self, member: Member) -> bytes:
        if self.kind == "folder" and not member.archive:
            return Path(winfs.long(self.path / member.name)).read_bytes()
        source = self.path / member.archive if member.archive else self.path
        inner = member.name.removeprefix(member.archive + "/") if member.archive else member.name
        with zipfile.ZipFile(winfs.long(source)) as archive:
            return archive.read(inner)


@dataclass(frozen=True)
class Skipped:
    path: Path
    reason: str


@dataclass
class DesktopScan:
    items: list[Item] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)


class _BadArchive(Exception):
    pass


class Untouchable(Exception):
    pass


def scan_desktop(settings: Settings, cache: Cache,
                 progress: Callable[[Path], None] = lambda path: None) -> DesktopScan:
    result = DesktopScan()
    with os.scandir(winfs.long(settings.desktop)) as entries:
        entries = sorted(entries, key=lambda e: e.name.casefold())
    own = {os.path.normcase(winfs.real(p)) for p in (settings.uni, settings.leftovers)}
    desktop = winfs.real(settings.desktop)
    for entry in entries:
        path = winfs.plain(entry.path)
        if os.path.normcase(desktop / entry.name) in own or _is_protected(entry.name):
            continue
        progress(path)
        try:
            _check(entry)
            result.items.append(_folder(entry, cache) if entry.is_dir() else _file(entry, cache))
        except (Untouchable, OSError) as error:
            result.skipped.append(Skipped(path, _reason(error)))
    return result


def _reason(error: Exception) -> str:
    return str(error) if isinstance(error, Untouchable) else f"can't be read: {error.strerror}"


def _is_protected(name: str) -> bool:
    return name.lower() == "desktop.ini" or name.startswith("~$") or \
        name.lower().endswith(SHORTCUTS)


def _check(entry: os.DirEntry):
    if winfs.is_link(entry):
        raise Untouchable("is a link to another place")
    if winfs.is_cloud_only(entry):
        raise Untouchable("is only in the cloud, not on this computer")
    if not entry.is_dir() and winfs.is_open_elsewhere(entry.path):
        raise Untouchable("is open in another program")


def _file(entry: os.DirEntry, cache: Cache) -> Item:
    info, path = entry.stat(), winfs.plain(entry.path)
    kind = "zip" if entry.name.lower().endswith(".zip") else "file"
    return Item(path, kind, info.st_size, info.st_mtime, cache.hashes(path))


def _folder(entry: os.DirEntry, cache: Cache) -> Item:
    item = Item(winfs.plain(entry.path), "folder", 0, entry.stat().st_mtime, _members=[])
    _collect(entry.path, "", item, cache)
    item.size = sum(m.size for m in item._members)
    item.mtime = max((m.mtime for m in item._members), default=item.mtime)
    return item


def _collect(folder: str, prefix: str, item: Item, cache: Cache):
    with os.scandir(folder) as entries:
        entries = sorted(entries, key=lambda e: e.name.casefold())
    for entry in entries:
        name = prefix + entry.name
        try:
            _check(entry)
        except Untouchable as error:
            raise Untouchable(f"{name} inside it {error}") from None
        if entry.is_dir():
            item.project |= entry.name == ".vscode"
            _collect(entry.path, name + "/", item, cache)
            continue
        if entry.name.lower().endswith(SHORTCUTS):
            item.has_shortcut = True
        if entry.name.lower() == "desktop.ini" or entry.name.lower().endswith(SHORTCUTS):
            continue
        item.project |= entry.name.lower().endswith(PROJECT_SUFFIXES)
        info = entry.stat()
        file = Member(name, info.st_size, info.st_mtime, cache.hashes(winfs.plain(entry.path)))
        if entry.name.lower().endswith(".zip"):
            try:
                item._members += _zip_members(winfs.plain(entry.path), name)
                continue
            except _BadArchive as error:
                item.problem = f"{name}: {error}"
        item._members.append(file)


def _zip_members(path: Path, archive_name: str = "") -> list[Member]:
    prefix = archive_name + "/" if archive_name else ""
    try:
        with zipfile.ZipFile(winfs.long(path)) as archive:
            files = [info for info in archive.infolist() if not info.is_dir()]
            if any(info.flag_bits & 1 for info in files):
                raise _BadArchive("the ZIP is password-protected")
            if sum(info.file_size for info in files) > MAX_UNPACKED:
                raise _BadArchive("the ZIP is too big to check")
            return [Member(prefix + info.filename, info.file_size, _zip_time(info),
                           digest(info.filename, archive.read(info)), archive_name)
                    for info in files]
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError,
            OSError, ValueError, lzma.LZMAError) as error:
        raise _BadArchive("the ZIP is damaged or can't be read") from error


def _zip_time(info: zipfile.ZipInfo) -> float:
    try:
        return datetime(*info.date_time).timestamp()
    except (ValueError, OSError):
        return 0.0


class _Fresh:
    """Stands in for the cache when the real contents matter."""
    hashes = staticmethod(compute)


def inspect(path: Path) -> Item:
    """Reads one Desktop entry again, trusting no cache. Raises Untouchable."""
    with os.scandir(winfs.long(path.parent)) as entries:
        entry = next((e for e in entries if e.name == path.name), None)
    if entry is None:
        raise Untouchable("is no longer there")
    _check(entry)
    return _folder(entry, _Fresh) if entry.is_dir() else _file(entry, _Fresh)
