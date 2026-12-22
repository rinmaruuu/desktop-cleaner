import contextlib
import hashlib
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from desktop_cleaner import winfs

# .sh is left out on purpose: with CRLF a script can fail on Linux, so the copies are not equal.
TEXT_SUFFIXES = frozenset("""
    .txt .md .log .csv .c .cc .cpp .cxx .h .hpp .java .py .js .ts .css .html .htm .xml .json .sql
    .s .asm .a51 .pm .ps1 .ini .yml .yaml .tex
""".split())
_MAX_TEXT = 50 * 2**20


@dataclass(frozen=True)
class Hashes:
    sha: str
    text_sha: str | None = None     # equal for texts that differ only in CRLF and LF


def text_digest(name: str, data: bytes) -> str | None:
    if os.path.splitext(name)[1].lower() not in TEXT_SUFFIXES or b"\0" in data:
        return None
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def digest(name: str, data: bytes) -> Hashes:
    return Hashes(hashlib.sha256(data).hexdigest(), text_digest(name, data))


def compute(path: Path | str) -> Hashes:
    path = winfs.long(path)
    if os.path.splitext(path)[1].lower() in TEXT_SUFFIXES and os.path.getsize(path) <= _MAX_TEXT:
        with open(path, "rb") as file:
            return digest(path, file.read())
    with open(path, "rb") as file:
        return Hashes(hashlib.file_digest(file, "sha256").hexdigest())


class Cache:
    """Speeds up scans. Never proof that a file is unchanged: hash again before moving anything."""

    _SCHEMA = """
        CREATE TABLE IF NOT EXISTS hashes (
            path TEXT PRIMARY KEY, size INTEGER, mtime INTEGER, sha TEXT, text_sha TEXT);
        CREATE TABLE IF NOT EXISTS documents (
            sha TEXT PRIMARY KEY, version INTEGER, readable INTEGER, pages INTEGER, text TEXT);
    """

    def __init__(self, file: Path):
        file.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._open(file)
        except sqlite3.DatabaseError:
            self._db.close()
            file.unlink()
            self._open(file)

    def _open(self, file: Path):
        self._db = sqlite3.connect(file)
        self._db.executescript(self._SCHEMA)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        with contextlib.suppress(sqlite3.Error):
            self._db.commit()
        self._db.close()

    def hashes(self, path: Path) -> Hashes:
        info = os.stat(winfs.long(path))
        key = os.path.normcase(winfs.plain(path))
        row = self._db.execute(
            "SELECT sha, text_sha FROM hashes WHERE path=? AND size=? AND mtime=?",
            (key, info.st_size, info.st_mtime_ns)).fetchone()
        if row:
            return Hashes(*row)
        result = compute(path)
        self._db.execute("REPLACE INTO hashes VALUES (?,?,?,?,?)",
                         (key, info.st_size, info.st_mtime_ns, result.sha, result.text_sha))
        return result
