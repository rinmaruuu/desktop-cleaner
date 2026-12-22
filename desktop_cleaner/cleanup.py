"""Carries out the answered plan. Each Desktop item is one job: it succeeds as a whole, or
everything already done for it is put back."""

import contextlib
import hashlib
import os
import shutil
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from desktop_cleaner import guard, ops, winfs
from desktop_cleaner.decide import MAX_VAULT_SIZE, Proposal, Target
from desktop_cleaner.desktop import Item, Untouchable, inspect
from desktop_cleaner.hashing import Hashes, compute
from desktop_cleaner.index import CopyIndex
from desktop_cleaner.journal import Journal
from desktop_cleaner.notes import LinkRequest, add_links, request_for
from desktop_cleaner.ops import Refused
from desktop_cleaner.plan import Plan
from desktop_cleaner.settings import Settings, Subject, check_places
from desktop_cleaner.undo import forward_name as temporary_name
from desktop_cleaner.undo import moved_away, reason_of, revert_job

_SPARE_SPACE = 50 * 2**20
LINKS = -1      # the job number of the index notes


class Refusal(Exception):
    """The cleanup did not start. Nothing was changed."""


@dataclass
class Choice:
    proposal: Proposal
    option: int | None      # None: skipped
    by_owner: bool = False  # the owner changed a proposal that needed no question


@dataclass
class Job:
    """Plain values only: the journal keeps it, so that a cleanup can be finished after a crash."""
    path: str
    size: int
    fingerprint: list                       # what the item held during the scan
    move_to: str = ""
    copies: list[dict] = field(default_factory=list)        # {"source", "target", "sha", "size"}
    replaces: str = ""
    replaces_sha: str = ""
    # For a leftover without a question: every file in it and where its safe copies are.
    needs_copies: list[dict] | None = None
    # For a leftover the owner chose: the vault files the question was about, as {"path", "sha"}.
    relies_on: list[dict] = field(default_factory=list)


@dataclass
class Jobs:
    jobs: list[Job] = field(default_factory=list)
    left: list[tuple[Path, str]] = field(default_factory=list)


@dataclass
class Moved:
    path: Path
    places: list[Path]
    leftover: bool


@dataclass
class Summary:
    moved: list[Moved] = field(default_factory=list)
    left: list[tuple[Path, str]] = field(default_factory=list)
    linked: list[Path] = field(default_factory=list)            # index notes with new links
    missing_links: list[Path] = field(default_factory=list)     # new vault files without a link
    open_obsidian: bool = False


def build_jobs(plan: Plan, choices: list[Choice], settings: Settings) -> Jobs:
    result = Jobs(left=[(s.path, s.reason) for s in plan.skipped])
    taken: set[str] = set()
    known = {copy.path: copy.hashes.sha for copy in plan.index.files}
    newest = newest_replacements(
        pair for choice in choices if choice.option is not None
        for pair in zip(choice.proposal.items, choice.proposal.options[choice.option].targets,
                        strict=True))
    replaced = {str(path) for path in newest}
    for choice in choices:
        for number, item in enumerate(choice.proposal.items):
            if choice.option is None:
                result.left.append((item.path, "you skipped it"))
                continue
            target = choice.proposal.options[choice.option].targets[number]
            if target.replaces and newest[target.replaces] is not item:
                result.left.append((item.path, f"a newer file, {newest[target.replaces].name}, "
                                    "replaces the same vault file"))
                continue
            job = _job(item, target, settings, taken)
            job.replaces_sha = known.get(target.replaces, "")
            if not job.move_to and not job.copies:
                result.left.append((item.path, "you kept it on the Desktop"))
                continue
            only_leftover = target.leftover and not target.vault
            if only_leftover and (choice.proposal.question or choice.by_owner):
                job.relies_on = [{"path": str(path), "sha": known[path]}
                                 for path in choice.proposal.copies if str(path) not in replaced]
                lost = choice.proposal.copies and not job.relies_on
            elif only_leftover and choice.proposal.situation != "S3":
                job.needs_copies = _safe_copies(item, plan.index, replaced)
                lost = any(not part["paths"] for part in job.needs_copies)
            else:
                lost = False
            if lost:
                result.left.append((item.path, "the vault file it is a copy of is being replaced"))
                continue
            result.jobs.append(job)
    return result


def newest_replacements(chosen: Iterable[tuple[Item, Target]]) -> dict[Path, Item]:
    """The item that wins when several should replace the same vault file."""
    newest = {}
    for item, target in chosen:
        other = newest.get(target.replaces)
        if target.replaces and (other is None or item.mtime > other.mtime):
            newest[target.replaces] = item
    return newest


def _job(item: Item, target: Target, settings: Settings, taken: set[str]) -> Job:
    job = Job(str(item.path), item.size, _fingerprint(item))
    destination = target.uni or target.personal
    if target.leftover:
        destination = _free_name(settings.leftovers / item.name, item.kind == "folder", taken)
    elif destination and os.path.normcase(destination) in taken:
        destination = _free_name(destination, item.kind == "folder", taken)
    if destination:
        taken.add(os.path.normcase(destination))
        job.move_to = str(destination)
    if target.vault:
        job.copies.append({"source": str(item.path), "target": str(target.vault),
                           "sha": item.hashes.sha, "size": item.size})
    members = {m.name: m for m in item.members()} if target.members else {}
    for name, place in target.members:
        job.copies.append({"source": str(item.path / name), "target": str(place),
                           "sha": members[name].hashes.sha, "size": members[name].size})
    if target.replaces:
        job.replaces = str(target.replaces)
    return job


def _fingerprint(item: Item) -> list:
    if item.kind != "folder":
        return [item.hashes.sha]
    return [[m.name, m.hashes.sha] for m in item.members()]


def _safe_copies(item: Item, index: CopyIndex, replaced: set[str]) -> list[dict]:
    def copies(hashes: Hashes) -> list[str]:
        return [path for path in _copies_of(hashes, index) if path not in replaced]

    parts = {item.name: item.hashes} if item.hashes else {}
    if item.kind != "file" and not (item.hashes and copies(item.hashes)):
        parts = {m.name: m.hashes for m in item.members()}
    return [{"name": name, "sha": h.sha, "text_sha": h.text_sha, "paths": copies(h)}
            for name, h in parts.items()]


def _copies_of(hashes: Hashes, index: CopyIndex) -> list[str]:
    found = index.identical(hashes.sha) or index.same_text(hashes.text_sha)
    return [str(copy.path) for copy in found]


def _free_name(path: Path, is_folder: bool, taken: set[str]) -> Path:
    stem, suffix = (path.name, "") if is_folder else (path.stem, path.suffix)
    candidate, number = path, 1
    while ops.exists(candidate) or os.path.normcase(candidate) in taken:
        number += 1
        candidate = path.with_name(f"{stem} ({number}){suffix}")
    taken.add(os.path.normcase(candidate))
    return candidate


# Running

def journal_folder(data: Path) -> Path:
    return data / "journal"


def _last(data: Path) -> Journal | None:
    """The last cleanup. One that moved nothing does not count: Undo still means the one before."""
    return next((j for j in Journal.newest_first(journal_folder(data)) if not _moved_nothing(j)),
                None)


def _moved_nothing(journal: Journal) -> bool:
    numbers = range(len(journal.header["jobs"]))
    return journal.ended and all(journal.jobs.get(n) for n in numbers) and not any(
        a["op"] != "folder" and not a["reverted"] for n in numbers for a in journal.actions(n))


def pending(data: Path) -> Journal | None:
    """A cleanup or an undo that was interrupted."""
    journal = _last(data)
    if journal is None or journal.marks.get("undone"):
        return None
    return journal if not journal.ended or journal.marks.get("undoing") else None


def run_cleanup(jobs: Jobs, settings: Settings, data: Path,
                progress: Callable[[Path], None] = lambda path: None) -> Summary:
    if pending(data):
        raise Refusal("The last cleanup was interrupted. Finish or undo it first")
    if not jobs.jobs:
        return Summary(left=jobs.left)
    _check_places(settings)
    _check_space(jobs.jobs, data)
    journal = Journal.create(journal_folder(data), {
        "jobs": [asdict(job) for job in jobs.jobs],
        "left": [[str(path), reason] for path, reason in jobs.left]})
    return _Runner(journal, settings, data, progress).run()


def finish_cleanup(settings: Settings, data: Path,
                   progress: Callable[[Path], None] = lambda path: None) -> Summary:
    """Carries on after a crash."""
    journal = pending(data)
    if journal is None or journal.marks.get("undoing"):
        raise Refusal("There is no cleanup to finish")
    _check_places(settings)
    return _Runner(journal, settings, data, progress).run()


def _check_places(settings: Settings) -> None:
    problems = check_places(settings)
    if problems:
        raise Refusal("\n".join(problems))


def free_space(path: Path) -> int:
    while not ops.exists(path):
        if path.parent == path:
            raise Refusal(f"The drive {path} is not available")
        path = path.parent
    return shutil.disk_usage(winfs.long(path)).free


def _check_space(jobs: list[Job], data: Path) -> None:
    needed, example = defaultdict(int), {}
    for job in jobs:
        writes = [(Path(c["target"]), c["size"]) for c in job.copies]
        if job.move_to and not ops.same_drive(Path(job.path), Path(job.move_to)):
            writes.append((Path(job.move_to), job.size))
        if job.replaces and not ops.same_drive(Path(job.replaces), data):
            with contextlib.suppress(OSError):      # if it is gone, that job will say so
                writes.append((data, os.path.getsize(winfs.long(job.replaces))))
        for path, size in writes:
            drive = ops.volume(path)
            needed[drive] += size
            example[drive] = path
    for drive, size in needed.items():
        if free_space(example[drive]) < size + _SPARE_SPACE:
            raise Refusal(f"Not enough free space on {example[drive].drive or example[drive]}: "
                          f"{(size + _SPARE_SPACE) / 2**20:.0f} MB needed")


class _Runner:
    def __init__(self, journal: Journal, settings: Settings, data: Path, progress):
        self.journal, self.settings, self.data = journal, settings, data
        self.progress = progress
        self.jobs = [Job(**job) for job in journal.header["jobs"]]
        self.backups = data / "backups" / journal.id

    def run(self) -> Summary:
        writes_vault = any(job.copies or job.replaces for job in self.jobs)
        self.vault_problem = guard.vault_problem(self.settings.vault) if writes_vault else None
        if self.vault_problem and self._vault_is_half_done():
            raise Refusal(f"{self.vault_problem}. Settle it first, then finish the cleanup")
        for number, job in enumerate(self.jobs):
            if number in self.journal.jobs:
                continue
            self.progress(Path(job.path))
            self.journal.finish_job(number, self._attempt(number, job))
        if LINKS not in self.journal.jobs:
            self.journal.mark("missing_links", self._add_links())
            self.journal.finish_job(LINKS)
        self.journal.mark("ended")
        return self._summary()

    def _vault_is_half_done(self) -> bool:
        unfinished = [n for n in (LINKS, *range(len(self.jobs))) if n not in self.journal.jobs]
        return _touches([a for n in unfinished for a in self.journal.actions(n)],
                        self.settings.vault)

    def _attempt(self, number: int, job: Job) -> str:
        """Returns why the item was left alone, or an empty string."""
        try:
            # After a crash the job may be half done. Starting it again is simpler than guessing.
            for _, problem in revert_job(self.journal, number, self.backups):
                raise Refused(problem)
            self._check(job)
            self._carry_out(number, job)
            return ""
        except (Refused, Untouchable, OSError) as error:
            reason = reason_of(error)
        for _, problem in revert_job(self.journal, number, self.backups):
            reason += f". Not everything could be put back: {problem}"
        return reason

    def _check(self, job: Job) -> None:
        if job.copies or job.replaces:
            # Obsidian Git may start a merge while the cleanup is running.
            problem = self.vault_problem or guard.unfinished_operation(self.settings.vault)
            if problem:
                raise Refused(problem)
            for copy in job.copies:
                if not winfs.is_inside(Path(copy["target"]), self.settings.vault):
                    raise Refused("its destination is outside the vault")
                if copy["size"] > MAX_VAULT_SIZE:
                    raise Refused("is too big for the vault")
        if _fingerprint(inspect(Path(job.path))) != job.fingerprint:
            raise Refused("changed since the scan")
        for part in job.needs_copies or []:
            if not any(_still_a_copy(part, Path(path), Path(job.path)) for path in part["paths"]):
                raise Refused(f"its safe copy is gone or has changed ({part['name']})")
        if job.relies_on and not any(_has_sha(x["path"], x["sha"]) for x in job.relies_on):
            raise Refused(f"the copy it was compared with is gone or has changed "
                          f"({job.relies_on[0]['path']})")
        if job.replaces and not _has_sha(job.replaces, job.replaces_sha):
            raise Refused("the vault file it would replace is gone or has changed since the scan")

    def _carry_out(self, number: int, job: Job) -> None:
        if job.replaces:
            old = Path(job.replaces)
            backup = self.backups / "replaced" / old.relative_to(self.settings.vault)
            os.makedirs(winfs.long(backup.parent), exist_ok=True)
            self._move(number, old, backup, "replaced")
        for copy in job.copies:
            source, target = Path(copy["source"]), Path(copy["target"])
            if ops.exists(target) and _has_sha(target, copy["sha"]):
                continue        # identical content: nothing to copy
            self._make_folders(number, target.parent)
            action = self.journal.begin(number, "copy", source=str(source), target=str(target),
                                        content=copy["sha"])
            ops.copy(source, target, copy["sha"], temporary_name(self.journal, action),
                     self._created(action))
            self.journal.done(action)
        if job.move_to:
            target = Path(job.move_to)
            self._make_folders(number, target.parent)
            self._move(number, Path(job.path), target, "original")

    def _add_links(self) -> list[str]:
        """Links the new vault files in their index notes. Returns those that found no place."""
        # After a crash. If the owner edited a note meanwhile, links already there are found.
        problem = guard.vault_problem(self.settings.vault)
        if not problem:
            revert_job(self.journal, LINKS, self.backups)
        notes, missing = defaultdict(list), []
        for number, job in enumerate(self.jobs):
            for copy in job.copies if not self.journal.jobs[number] else []:
                found = request_for(Path(copy["target"]), self.settings)
                if found:
                    note, subject, request = found
                    notes[note].append((subject, request, copy["target"]))
        for note, entries in notes.items():
            targets = {request.path: target for _, request, target in entries}
            if problem:
                missing += targets.values()
                continue
            try:
                left = self._edit_note(note, entries[0][0], [r for _, r, _ in entries])
            except (Refused, OSError, UnicodeDecodeError):
                left = [r for _, r, _ in entries]
            missing += [targets[r.path] for r in left]
        return missing

    def _edit_note(self, note: Path, subject: Subject, requests: list[LinkRequest]):
        data = Path(winfs.long(note)).read_bytes()
        text, missing = add_links(data.decode("utf-8"), requests, subject.lab_words)
        new = text.encode("utf-8")
        if new == data:
            return missing
        before = hashlib.sha256(data).hexdigest()
        # Every attempt is in the journal, so this name was never used.
        attempt = str(len(self.journal.actions(LINKS)))
        backup = self.backups / "notes" / attempt / note.relative_to(self.settings.vault)
        action = self.journal.begin(
            LINKS, "note", target=str(note), backup=str(backup), before=before,
            after=hashlib.sha256(new).hexdigest(), time=os.stat(winfs.long(note)).st_mtime_ns)
        temporary = temporary_name(self.journal, action)
        os.makedirs(winfs.long(backup.parent), exist_ok=True)
        ops.copy(note, backup, before, temporary)
        ops.replace_note(note, new, before, temporary)
        self.journal.done(action)
        return missing

    def _move(self, number: int, source: Path, target: Path, role: str) -> None:
        content = ops.content_of(source)
        if role == "original" and isinstance(content, str) and [content] != self.jobs[number].fingerprint:
            raise Refused("changed since the scan")
        action = self.journal.begin(number, "move", source=str(source), target=str(target),
                                    content=content, role=role, source_id=ops.file_id(source))
        ops.move(source, target, content, temporary_name(self.journal, action),
                 self._created(action))
        self.journal.done(action)

    def _created(self, action: dict) -> Callable[[list[int]], None]:
        return lambda identity: self.journal.created(action, identity)

    def _make_folders(self, number: int, folder: Path) -> None:
        missing = []
        while not ops.exists(folder):
            if folder.parent == folder:
                raise Refused(f"the drive {folder} is not available")
            if folder in (self.settings.vault, self.settings.uni, self.settings.desktop):
                # A new one would only look like the place that is gone.
                raise Refused(f"the folder {folder} is gone")
            missing.append(folder)
            folder = folder.parent
        for path in reversed(missing):
            action = self.journal.begin(number, "folder", target=str(path))
            ops.make_folder(path, temporary_name(self.journal, action), self._created(action))
            self.journal.done(action)

    def _summary(self) -> Summary:
        summary = Summary(left=[(Path(p), reason) for p, reason in self.journal.header["left"]])
        wrote_vault = False
        for number, job in enumerate(self.jobs):
            reason = self.journal.jobs[number]
            if reason:
                summary.left.append((Path(job.path), reason))
                continue
            places = [Path(c["target"]) for c in job.copies]
            places += [Path(job.move_to)] if job.move_to else []
            leftover = bool(job.move_to) and winfs.is_inside(
                Path(job.move_to), self.settings.leftovers)
            summary.moved.append(Moved(Path(job.path), places, leftover))
            wrote_vault |= bool(job.copies)
        summary.linked = [Path(a["target"]) for a in self.journal.actions(LINKS)
                          if a["done"] and not a["reverted"]]
        summary.missing_links = [Path(p) for p in self.journal.marks["missing_links"]]
        summary.open_obsidian = wrote_vault and not winfs.is_running("Obsidian.exe")
        return summary


def _has_sha(path: Path | str, sha: str) -> bool:
    try:
        return compute(path).sha == sha
    except OSError:
        return False


def _touches(actions: list[dict], vault: Path) -> bool:
    return any(winfs.is_inside(Path(a[end]), vault) for a in actions if not a["reverted"]
               for end in ("source", "target") if end in a)


def _still_a_copy(part: dict, path: Path, item: Path) -> bool:
    try:
        # A file is not a copy of itself, whatever way its path is written.
        if winfs.is_inside(os.path.realpath(path), os.path.realpath(item)):
            return False
        hashes = compute(path)
    except OSError:
        return False
    return hashes.sha == part["sha"] or (
        part["text_sha"] is not None and hashes.text_sha == part["text_sha"])


# Undo

@dataclass
class UndoSummary:
    restored: list[Path] = field(default_factory=list)
    problems: list[tuple[Path, str]] = field(default_factory=list)


def undoable(data: Path) -> datetime | None:
    """When the cleanup that Undo would reverse was started."""
    journal = _last(data)
    if journal is None or journal.marks.get("undone") is True:
        return None
    return journal.started


def undo_last(settings: Settings, data: Path) -> UndoSummary:
    """Reverses the last cleanup, also one that was interrupted, and carries on with
    an undo that was interrupted."""
    journal = _last(data)
    if journal is None or journal.marks.get("undone") is True:
        raise Refusal("There is no cleanup to undo")
    numbers = [LINKS, *reversed(range(len(journal.header["jobs"])))]
    if _touches([a for number in numbers for a in journal.actions(number)], settings.vault):
        problem = guard.vault_problem(settings.vault)
        if problem:
            raise Refusal(f"{problem}. Settle it first, then undo")
    journal.mark("undone", False)
    journal.mark("undoing")
    summary, backups = UndoSummary(), data / "backups" / journal.id
    gone = [Path(a["target"]) for number in numbers for a in journal.actions(number)
            if moved_away(a, backups)]
    for number in numbers:
        original = next((a for a in journal.actions(number)
                         if a.get("role") == "original" and not a["reverted"]), None)
        summary.problems += revert_job(journal, number, backups)
        if original and original["reverted"] and not journal.jobs.get(number):
            summary.restored.append(Path(original["source"]))
    # With problems left, Undo can be tried again, but nothing has to wait for it.
    journal.mark("undone", "partly" if summary.problems else True)
    summary.problems += [(path, "is no longer there. If you moved it, it is still in the new place")
                         for path in gone]
    return summary
