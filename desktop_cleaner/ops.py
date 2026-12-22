"""The only code that changes the owner's files. Nothing here overwrites or deletes, except
the source of a move between drives once its copy is verified."""

import hashlib
import os
import shutil
import stat
from collections.abc import Callable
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


def file_id(path: Path) -> list[int]:
    """Stays the same when the file or folder is renamed on its drive."""
    info = os.stat(winfs.long(path))
    return [info.st_dev, info.st_ino]


def _ignore(identity: list[int]) -> None:
    pass


# `created` is told the identity of the new file or folder just before it gets its final name.
# Undo relies on it to tell what the app made from what someone else put there.

def copy(source: Path, target: Path, sha: str, temporary: str,
         created: Callable[[list[int]], None] = _ignore) -> None:
    """Copies one file. `target` appears only when it is complete and verified."""
    if exists(target):
        raise Refused(f"{target} already exists")
    if not exists(source):
        raise Refused(f"{source} is no longer there")
    part = target.with_name(temporary)
    try:
        discard(part)       # left by a crash
        checkpoint()
        with open(winfs.long(source), "rb") as reader, open(winfs.long(part), "xb") as writer:
            shutil.copyfileobj(reader, writer, 2**20)
            writer.flush()
            os.fsync(writer.fileno())
        checkpoint()
        _copy_extras(source, part)
        if file_sha(part) != sha:
            raise Refused("changed since the scan, or the copy failed")
        created(file_id(part))
        rename(part, target)
    except (OSError, Refused):
        discard(part)
        raise


def _copy_extras(source: Path, target: Path) -> None:
    """Extra streams, times and attributes of a file or folder."""
    for name in winfs.extra_streams(source):
        try:
            _copy_stream(source, target, name)
        except OSError:
            # The mark of a downloaded file is not the owner's data. Anything else may be.
            if name != ":Zone.Identifier":
                raise Refused(f"has extra data ({name}) that can't be kept there") from None
    shutil.copystat(winfs.long(source), winfs.long(target))
    winfs.copy_attributes(source, target)


def _copy_stream(source: Path, target: Path, name: str) -> None:
    with open(winfs.long(source) + name, "rb") as reader:
        data = reader.read()
    with open(winfs.long(target) + name, "wb") as writer:
        writer.write(data)


def move(source: Path, target: Path, content: Content, temporary: str,
         created: Callable[[list[int]], None] = _ignore) -> None:
    if exists(target):
        raise Refused(f"{target} already exists")
    if same_drive(source, target.parent):
        rename(source, target)
        return
    if isinstance(content, str):
        copy(source, target, content, temporary, created)
    else:
        _copy_folder(source, target, content, temporary, created)
    remove_source(source, content, target)


def rename(source: Path, target: Path) -> None:
    checkpoint()
    try:
        winfs.rename(source, target)
    except FileExistsError:
        raise Refused(f"{target} already exists") from None
    checkpoint()


def make_folder(path: Path, temporary: str,
                created: Callable[[list[int]], None] = _ignore) -> None:
    part = path.with_name(temporary)
    try:
        checkpoint()
        os.mkdir(winfs.long(part))
        created(file_id(part))
        rename(part, path)
    except (OSError, Refused):
        remove_empty_folder(part)
        raise


def _copy_folder(source: Path, target: Path, content: dict, temporary: str,
                 created: Callable[[list[int]], None]) -> None:
    part = target.with_name(temporary)
    try:
        discard(part)
        checkpoint()
        os.mkdir(winfs.long(part))
        for folder in content["folders"]:
            os.mkdir(winfs.long(part / folder))
        for name, sha in content["files"].items():
            copy(source / name, part / name, sha, temporary)
        copy_folder_extras(source, part, content)
        if content_of(source) != content:
            raise Refused("changed since the scan")
        created(file_id(part))
        rename(part, target)
    except (OSError, Refused):
        discard(part)
        raise


def copy_folder_extras(source: Path, target: Path, content: dict) -> None:
    # Deepest first, because every change inside a folder touches its time.
    for folder in sorted(content["folders"], key=len, reverse=True):
        _copy_extras(source / folder, target / folder)
    _copy_extras(source, target)


def remove_source(source: Path, content: Content, verified: Path) -> None:
    """Second half of a move between drives."""
    if content_of(verified) != content:
        raise Refused("the copy on the other drive is not complete")
    if isinstance(content, str):
        _remove_file(source, content)
        return
    if content_of(source) != content:
        raise Refused("changed while the folder was being moved")
    for name, sha in content["files"].items():
        _remove_file(source / name, sha)
    # Only empty folders can be removed, so a file added meanwhile stays.
    for folder in sorted(content["folders"], key=len, reverse=True):
        remove_empty_folder(source / folder)
    if not remove_empty_folder(source):
        raise Refused("changed while the folder was being moved")


def _remove_file(path: Path, sha: str) -> None:
    """Checks and removes in one go: nobody can save the file in between."""
    checkpoint()
    long = winfs.long(path)
    read_only = os.stat(long).st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
    if read_only:
        os.chmod(long, stat.S_IWRITE | stat.S_IREAD)
    removed = False
    try:
        with winfs.held_for_removal(path) as (file, remove):
            if hashlib.file_digest(file, "sha256").hexdigest() != sha:
                raise Refused(f"{path.name} changed while it was being moved")
            remove()
            removed = True
    finally:
        if read_only and not removed:
            os.chmod(long, stat.S_IREAD)
    checkpoint()


def replace_note(path: Path, data: bytes, expected_sha: str, temporary: str) -> None:
    """The one place where a file is replaced: an index note, after its backup is made."""
    part, old = path.with_name(temporary), path.with_name(old_name(temporary))
    try:
        discard(part)
        checkpoint()
        with open(winfs.long(part), "xb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        checkpoint()
        if exists(old) or file_sha(path) != expected_sha:
            raise Refused(f"{path.name} has changed")
        winfs.replace_file(path, part, old)
        checkpoint()
    except (OSError, Refused):
        if not exists(path) and exists(old):
            rename(old, path)
        discard(part)
        raise
    # Obsidian may have saved the note at the very last moment.
    if file_sha(old) != expected_sha:
        rename(path, part)
        rename(old, path)
        discard(part)
        raise Refused(f"{path.name} has changed")
    discard(old)
    checkpoint()


def old_name(temporary: str) -> str:
    return temporary.replace(".part", ".old.part")


def remove_empty_folder(path: Path) -> bool:
    checkpoint()
    long = winfs.long(path)
    try:
        read_only = os.stat(long).st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
        if read_only:
            os.chmod(long, stat.S_IWRITE | stat.S_IREAD)
        try:
            os.rmdir(long)
        except OSError:
            if read_only:
                os.chmod(long, stat.S_IREAD)
            raise
    except OSError:
        return False
    checkpoint()
    return True


def discard(part: Path) -> None:
    """Removes the app's own unfinished copy. The caller knows that its source is in place."""
    long = winfs.long(part)
    if os.path.isdir(long):
        shutil.rmtree(long, onexc=_writable_and_retry)
    elif os.path.lexists(long):
        os.chmod(long, stat.S_IWRITE | stat.S_IREAD)
        os.remove(long)


def _writable_and_retry(function, path, _error) -> None:
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    function(path)
