"""Puts things back: after a failed job, after a crash, and when the owner clicks Undo.

An action may have been interrupted at any point, so its record only says what was intended.
What really happened is read from the disk. Equal contents do not prove that the app made a file:
the owner or Git may have put the same one there. The recorded identity does."""

import os
from pathlib import Path

from desktop_cleaner import ops, winfs
from desktop_cleaner.journal import Journal
from desktop_cleaner.ops import Content, Refused, content_of, exists


def revert_job(journal: Journal, job: int, backups: Path) -> list[tuple[Path, str]]:
    """Newest action first. Returns what could not be put back, and why. Those actions stay
    open in the journal, so that Undo can be tried again."""
    actions = [a for a in journal.actions(job) if not a["reverted"]]
    problems = []
    for action in reversed(actions):
        try:
            if _REVERT[action["op"]](journal, action, backups) is not False:
                journal.reverted(action)
        except (Refused, OSError) as error:
            if action.get("role") == "original":
                # The owner's file can't come back, so its copy in the vault must stay too.
                return [(Path(action["source"]), reason_of(error))]
            place = action["source"] if action["op"] == "move" else action["target"]
            problems.append((Path(place), reason_of(error)))
    return problems


def reason_of(error: Exception) -> str:
    if isinstance(error, OSError):
        return f"Windows refused: {error.strerror or error}"
    return str(error)


def forward_name(journal: Journal, action: dict) -> str:
    return f"~dc-{journal.id}-{action['n']}.part"


def _backward_name(journal: Journal, action: dict) -> str:
    return f"~dc-{journal.id}-u{action['n']}.part"


def _is_ours(action: dict) -> bool:
    target = Path(action["target"])
    if not exists(target):
        return False
    identity = ops.file_id(target)
    return action["done"] or identity in (action.get("created"), action.get("source_id"))


def _holds(path: Path, content: Content) -> bool:
    try:
        return exists(path) and content_of(path) == content
    except Refused:
        return False


def _is_part(found: Content, whole: Content) -> bool:
    if isinstance(found, str) or isinstance(whole, str):
        return found == whole
    return found["files"].items() <= whole["files"].items() \
        and set(found["folders"]) <= set(whole["folders"])


def _is_unfinished_copy(part: Path, source: Path) -> bool:
    """Whether everything in `part` is also in `source`. The owner may have worked in it."""
    if not os.path.isdir(winfs.long(part)):
        return _begins_with(source, part)
    for folder, _, files in os.walk(winfs.long(part)):
        here = winfs.plain(folder)
        original = source / here.relative_to(part)
        for name in files:
            # Files are copied under temporary names here too.
            wanted = [original / name] if not name.startswith("~dc-") else (
                [p for p in original.iterdir() if p.is_file()] if original.is_dir() else [])
            if not any(_begins_with(whole, here / name) for whole in wanted):
                return False
    return True


def _begins_with(whole: Path, part: Path) -> bool:
    try:
        with open(winfs.long(whole), "rb") as a, open(winfs.long(part), "rb") as b:
            while chunk := b.read(2**20):
                if a.read(len(chunk)) != chunk:
                    return False
        return True
    except OSError:
        return False


def _settle(journal, action, backups, part: Path, final: Path | None, source: Path) -> None:
    """Deals with a copy that a crash left under its temporary name."""
    if not exists(part):
        return
    if _holds(source, action["content"]) and _is_unfinished_copy(part, source):
        ops.discard(part)
    elif final and not exists(final) and _holds(part, action["content"]):
        # A power cut can lose the last rename and keep the removal of the source.
        ops.rename(part, final)
    else:
        _set_aside(journal, action, part, backups)


def _revert_folder(journal: Journal, action: dict, backups: Path) -> bool:
    """False: not empty yet, so a repeated Undo has to look again."""
    target = Path(action["target"])
    ops.remove_empty_folder(target.with_name(forward_name(journal, action)))
    if not _is_ours(action):
        return True
    ops.remove_empty_folder(target)
    return not exists(target)


def moved_away(action: dict, backups: Path) -> bool:
    """Whether the owner took away a copy that the cleanup made."""
    return (action["op"] == "copy" and action["done"] and not action["reverted"]
            and not exists(Path(action["target"]))
            and not exists(backups / "undone" / str(action["n"])))


def _revert_copy(journal: Journal, action: dict, backups: Path) -> None:
    source, target = Path(action["source"]), Path(action["target"])
    _settle(journal, action, backups, target.with_name(forward_name(journal, action)), None, source)
    if not _is_ours(action):
        return
    if content_of(target) != action["content"]:
        raise Refused(f"{target} has changed since the cleanup, so it stays")
    _set_aside(journal, action, target, backups)


def _revert_move(journal: Journal, action: dict, backups: Path) -> None:
    source, target, content = Path(action["source"]), Path(action["target"]), action["content"]
    back = _backward_name(journal, action)
    _settle(journal, action, backups, target.with_name(forward_name(journal, action)), target,
            source)
    _settle(journal, action, backups, source.with_name(back), source, target)
    if exists(source):
        _finish_move_back(journal, action, backups)
        return
    if not exists(target):
        raise Refused(f"is no longer in {target.parent}")
    if content_of(target) != content:
        raise Refused(f"has changed since the cleanup, so it stays in {target.parent}")
    os.makedirs(winfs.long(source.parent), exist_ok=True)
    ops.move(target, source, content, back)


def _finish_move_back(journal: Journal, action: dict, backups: Path) -> None:
    """Something is in the old place: the original, what is left of it, or another file."""
    source, target, content = Path(action["source"]), Path(action["target"]), action["content"]
    ours, whole = _is_ours(action), _holds(source, content)
    another = Refused(f"there is another file with this name in {source.parent} now")
    if not whole:
        if action["done"] or ops.file_id(source) != action["source_id"]:
            if ours or action["done"]:
                raise another
            return
        if isinstance(content, dict) and "created" in action:
            # A move between drives stopped while it was removing the source.
            _restore_missing(source, target, content, _backward_name(journal, action))
    if not ours:
        return
    if not _is_part(content_of(target), content):
        raise Refused(f"has changed in {target.parent} since the cleanup, so that copy stays")
    _set_aside(journal, action, target, backups)


def _restore_missing(source: Path, copy: Path, content: dict, temporary: str) -> None:
    for folder, _, files in os.walk(winfs.long(source)):
        if temporary in files:
            ops.discard(winfs.plain(folder) / temporary)
    here = content_of(source)
    missing = [name for name in content["files"] if name not in here["files"]]
    if not missing and set(content["folders"]) <= set(here["folders"]):
        return
    for folder in content["folders"]:
        os.makedirs(winfs.long(source / folder), exist_ok=True)
    for name in missing:
        ops.copy(copy / name, source / name, content["files"][name], temporary)
    ops.copy_folder_extras(copy, source, content)


def _revert_note(journal: Journal, action: dict, backups: Path) -> None:
    note, backup = Path(action["target"]), Path(action["backup"])
    forward, back = forward_name(journal, action), _backward_name(journal, action)
    for name in (forward, back):
        old = note.with_name(ops.old_name(name))
        if exists(old):
            if not exists(note):
                ops.rename(old, note)
            elif content_of(old) in (action["before"], action["after"]):
                ops.discard(old)
            else:
                _set_aside(journal, action, old, backups)
    if not exists(note):
        raise Refused(f"{note} is no longer there")
    for place in (note.with_name(forward), note.with_name(back), backup.with_name(forward)):
        ops.discard(place)
    now = content_of(note)
    if now != action["before"]:
        if now != action["after"]:
            raise Refused(f"{note} has changed since the cleanup, so its links stay")
        ops.replace_note(note, Path(winfs.long(backup)).read_bytes(), now, back)
    os.utime(winfs.long(note), ns=(action["time"], action["time"]))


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
