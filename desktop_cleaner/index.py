import os
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from desktop_cleaner import winfs
from desktop_cleaner.hashing import Cache, Hashes

SKIPPED_FOLDERS = {".git", ".obsidian", ".trash"}


@dataclass(frozen=True)
class Copy:
    path: Path
    place: str      # "vault" or "uni"
    hashes: Hashes
    size: int
    mtime: float


@dataclass
class CopyIndex:
    """Every file that counts as a safe copy."""
    files: list[Copy] = field(default_factory=list)
    unreadable: list[Path] = field(default_factory=list)

    def __post_init__(self):
        self._by_sha, self._by_text = defaultdict(list), defaultdict(list)

    @classmethod
    def build(cls, places: dict[str, Path], cache: Cache,
              progress: Callable[[Path], None] = lambda path: None) -> "CopyIndex":
        index = cls()
        for place, root in places.items():
            for entry in _files(winfs.long(root)):
                path = winfs.plain(entry.path)
                progress(path)
                try:
                    info = entry.stat()
                    index._add(Copy(path, place, cache.hashes(path), info.st_size, info.st_mtime))
                except OSError:
                    index.unreadable.append(path)
        return index

    def _add(self, copy: Copy):
        self.files.append(copy)
        self._by_sha[copy.hashes.sha].append(copy)
        if copy.hashes.text_sha:
            self._by_text[copy.hashes.text_sha].append(copy)

    def identical(self, sha: str) -> list[Copy]:
        return list(self._by_sha.get(sha, []))

    def same_text(self, text_sha: str | None) -> list[Copy]:
        return list(self._by_text.get(text_sha, [])) if text_sha else []


def _files(folder: str) -> Iterator[os.DirEntry]:
    with os.scandir(folder) as entries:
        entries = sorted(entries, key=lambda e: e.name)
    for entry in entries:
        if winfs.is_link(entry) or winfs.is_cloud_only(entry):
            continue
        if entry.is_dir():
            if entry.name not in SKIPPED_FOLDERS:
                yield from _files(entry.path)
        elif not (entry.name.startswith("~dc-") and entry.name.endswith(".part")):
            yield entry
