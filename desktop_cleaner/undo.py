"""Puts things back: after a failed job, after a crash, and when the owner clicks Undo.

An action may have been interrupted at any point, so its record only says what was intended.
What really happened is read from the disk."""

import os
from pathlib import Path

from desktop_cleaner import ops, winfs
from desktop_cleaner.journal import Journal
from desktop_cleaner.ops import Refused, content_of, exists


def revert_job(journal: Journal, job: int, backups: Path) -> None:
    """Newest action first. Raises Refused when something changed, leaving that alone."""
    actions = [a for a in journal.actions(job) if not a["reverted"]]
    for action in actions:
        _discard_unfinished(journal, action)
    for action in actions:
        if action.get("role") == "original":
            # Checked before anything else: if the owner's file can't come back,
            # its copy in the vault must stay too.
            _check_original(action)
    for action in reversed(actions):
        _REVERT[action["op"]](journal, action, backups)
        journal.reverted(action)


def _temporary_name(journal: Journal, action: dict) -> str:
    return f"~dc-{journal.id}-u{action['n']}.part"


def _discard_unfinished(journal: Journal, action: dict) -> None:
    """Removes half-made copies that a crash left. Their names belong to this action only."""
    names = {_temporary_name(journal, action), f"~dc-{journal.id}-{action['n']}.part"}
    places = [Path(action[key]) for key in ("source", "target", "backup") if key in action]
    for place in places:
        for name in names:
            ops.discard(place.with_name(name))
        for folder, folders, files in os.walk(winfs.long(place)):
            for name in names & {*folders, *files}:
                ops.discard(Path(folder) / name)


def _check_original(action: dict) -> None:
    source, target, content = Path(action["source"]), Path(action["target"]), action["content"]
    if exists(target):
        if not exists(source):
            if content_of(target) != content:
                raise Refused(f"has changed since the cleanup, so it stays in {target.parent}")
        elif not _is_part(content_of(source), content):
            raise Refused("there is another file with this name on the Desktop now")
    elif not exists(source):
        raise Refused(f"is no longer in {target.parent}")
    elif action["done"] and content_of(source) != content:
        raise Refused("there is another file with this name on the Desktop now")


def _revert_folder(journal: Journal, action: dict, backups: Path) -> None:
    ops.remove_empty_folder(Path(action["target"]))


def _revert_copy(journal: Journal, action: dict, backups: Path) -> None:
    target = Path(action["target"])
    if not exists(target):
        return
    if content_of(target) != action["content"]:
        if not action["done"]:
            return          # not ours: someone else's file was there first
        raise Refused(f"{target} has changed since the cleanup, so it stays")
    _set_aside(journal, action, target, backups)


def _revert_move(journal: Journal, action: dict, backups: Path) -> None:
    source, target, content = Path(action["source"]), Path(action["target"]), action["content"]
    temporary = _temporary_name(journal, action)
    if not exists(target):
        if not exists(source):
            raise Refused(f"{target} is no longer there")
        return
    now = content_of(target)
    if not exists(source):
        if now != content:
            raise Refused(f"{target} has changed since the cleanup, so it stays")
        os.makedirs(winfs.long(source.parent), exist_ok=True)
        ops.move(target, source, content, temporary)
        return
    # Both exist: a move between drives was stopped while its source was being removed.
    if not _is_part(now, content):
        if action["done"]:
            raise Refused(f"{source} is taken by another file")
        return
    here = content_of(source)
    if here != content:
        if now != content or not _is_part(here, content):
            raise Refused(f"{source} is taken by another file")
        _restore_missing(target, source, content, here, temporary)
    _set_aside(journal, action, target, backups)


def _revert_note(journal: Journal, action: dict, backups: Path) -> None:
    note, backup = Path(action["target"]), Path(action["backup"])
    if not exists(note):
        raise Refused(f"{note} is no longer there")
    now = content_of(note)
    if now != action["before"]:
        if now != action["after"]:
            raise Refused(f"{note} has changed since the cleanup, so its links stay")
        ops.write_note(note, Path(winfs.long(backup)).read_bytes(), now,
                       _temporary_name(journal, action))
    os.utime(winfs.long(note), ns=(action["time"], action["time"]))


def _is_part(found: ops.Content, whole: ops.Content) -> bool:
    if isinstance(found, str) or isinstance(whole, str):
        return found == whole
    return found["files"].items() <= whole["files"].items() \
        and set(found["folders"]) <= set(whole["folders"])


def _restore_missing(copy: Path, source: Path, content: dict, here: dict, temporary: str) -> None:
    for folder in content["folders"]:
        os.makedirs(winfs.long(source / folder), exist_ok=True)
    for name, sha in content["files"].items():
        if name not in here["files"]:
            ops.copy(copy / name, source / name, sha, temporary)


def _set_aside(journal: Journal, action: dict, path: Path, backups: Path) -> None:
    """Copies made by the cleanup go to the backup folder: the app deletes nothing."""
    folder, number = backups / "undone" / str(action["n"]), 1
    while exists(folder / path.name):
        number += 1
        folder = backups / "undone" / f"{action['n']}-{number}"
    os.makedirs(winfs.long(folder), exist_ok=True)
    ops.move(path, folder / path.name, content_of(path), f"~dc-{journal.id}-s{action['n']}.part")


_REVERT = {"folder": _revert_folder, "copy": _revert_copy, "move": _revert_move,
           "note": _revert_note}
