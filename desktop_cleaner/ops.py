"""The only code that changes the owner's files. Nothing here overwrites or deletes, except
the source of a move between drives once its copy is verified."""

import os
import shutil
import stat
from pathlib import Path

from desktop_cleaner import winfs
from desktop_cleaner.hashing import compute

# What a file or folder holds: a SHA-256, or for a folder {"files": {name: sha}, "folders": [...]}.
Content = str | dict


class Refused(Exception):
    """The file is left alone, and this is why."""


def checkpoint() -> None:
    """Called around every change on disk, so that tests can stop the app at each of them."""


def same_drive(a: Path, b: Path) -> bool:
    return volume(a) == volume(b)


def volume(path: Path) -> int | str:
    path = winfs.plain(path)
    while not os.path.exists(winfs.long(path)) and path.parent != path:
        path = path.parent
    try:
        return os.stat(winfs.long(path)).st_dev
    except OSError:
        return path.drive.upper()


def exists(path: Path) -> bool:
    return os.path.lexists(winfs.long(path))


def file_sha(path: Path) -> str:
    return compute(path).sha


def content_of(path: Path) -> Content:
    if not os.path.isdir(winfs.long(path)):
        return file_sha(path)
    files, folders = {}, []

    def collect(folder: str, prefix: str):
        with os.scandir(folder) as entries:
            for entry in sorted(entries, key=lambda e: e.name):
                if winfs.is_link(entry):
                    raise Refused(f"has a link inside: {prefix}{entry.name}")
                if entry.is_dir():
                    folders.append(prefix + entry.name)
                    collect(entry.path, f"{prefix}{entry.name}/")
                else:
                    files[prefix + entry.name] = file_sha(entry.path)

    collect(winfs.long(path), "")
    return {"files": files, "folders": folders}


def copy(source: Path, target: Path, sha: str, temporary: str) -> None:
    """Copies one file. `target` appears only when it is complete and verified."""
    if exists(target):
        raise Refused(f"{target} already exists")
    part = target.with_name(temporary)
    try:
        discard(part)       # left by a crash
        checkpoint()
        with open(winfs.long(source), "rb") as reader, open(winfs.long(part), "xb") as writer:
            shutil.copyfileobj(reader, writer, 2**20)
            writer.flush()
            os.fsync(writer.fileno())
        checkpoint()
        shutil.copystat(winfs.long(source), winfs.long(part))
        if file_sha(part) != sha:
            raise Refused("changed since the scan, or the copy failed")
        _rename(part, target)
    except (OSError, Refused):
        discard(part)
        raise


def move(source: Path, target: Path, content: Content, temporary: str) -> None:
    if exists(target):
        raise Refused(f"{target} already exists")
    if same_drive(source, target.parent):
        _rename(source, target)
    elif isinstance(content, str):
        copy(source, target, content, temporary)
        remove_source(source, content, target)
    else:
        _copy_folder(source, target, content, temporary)
        remove_source(source, content, target)


def _rename(source: Path, target: Path) -> None:
    checkpoint()
    try:
        os.rename(winfs.long(source), winfs.long(target))      # on Windows refuses to overwrite
    except FileExistsError:
        raise Refused(f"{target} already exists") from None
    checkpoint()


def _copy_folder(source: Path, target: Path, content: dict, temporary: str) -> None:
    part = target.with_name(temporary)
    try:
        discard(part)
        checkpoint()
        os.mkdir(winfs.long(part))
        for folder in content["folders"]:
            os.mkdir(winfs.long(part / folder))
        for name, sha in content["files"].items():
            copy(source / name, part / name, sha, temporary)
        if content_of(source) != content:
            raise Refused("changed since the scan")
        _rename(part, target)
    except (OSError, Refused):
        discard(part)
        raise


def remove_source(source: Path, content: Content, verified: Path) -> None:
    """Second half of a move between drives."""
    if content_of(verified) != content:
        raise Refused("the copy on the other drive is not complete")
    if isinstance(content, str):
        if file_sha(source) != content:
            raise Refused("changed while it was being moved")
        _remove_file(source)
        return
    for name, sha in content["files"].items():
        if exists(source / name):
            if file_sha(source / name) != sha:
                raise Refused(f"{name} changed while the folder was being moved")
            _remove_file(source / name)
    # Only empty folders can be removed, so a file added meanwhile stays.
    for folder in sorted(content["folders"], key=len, reverse=True):
        if exists(source / folder):
            remove_empty_folder(source / folder)
    if not remove_empty_folder(source):
        raise Refused("changed while the folder was being moved")


def _remove_file(path: Path) -> None:
    checkpoint()
    os.chmod(winfs.long(path), stat.S_IWRITE | stat.S_IREAD)
    os.remove(winfs.long(path))
    checkpoint()


def write_note(path: Path, data: bytes, expected_sha: str, temporary: str) -> None:
    """The one place where a file is replaced: an index note, after its backup is made."""
    part = path.with_name(temporary)
    try:
        discard(part)
        checkpoint()
        with open(winfs.long(part), "xb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        checkpoint()
        # As late as possible: Obsidian may be saving the same note.
        if file_sha(path) != expected_sha:
            raise Refused(f"{path.name} has changed")
        os.replace(winfs.long(part), winfs.long(path))
        checkpoint()
    except (OSError, Refused):
        discard(part)
        raise


def remove_empty_folder(path: Path) -> bool:
    checkpoint()
    try:
        os.rmdir(winfs.long(path))
    except OSError:
        return False
    checkpoint()
    return True


def discard(part: Path) -> None:
    """Removes the app's own unfinished copy. Its source is still in place."""
    long = winfs.long(part)
    if os.path.isdir(long):
        shutil.rmtree(long, onexc=_writable_and_retry)
    elif os.path.lexists(long):
        os.chmod(long, stat.S_IWRITE | stat.S_IREAD)
        os.remove(long)


def _writable_and_retry(function, path, _error) -> None:
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    function(path)
