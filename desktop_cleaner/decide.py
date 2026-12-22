"""Proposes a place for every Desktop item: situations S1-S13 from SPEC.md, section 5."""

import os
import re
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial
from pathlib import Path, PurePath

from desktop_cleaner import winfs
from desktop_cleaner.classify import CODE, IMAGES, Classifier, Guess
from desktop_cleaner.desktop import Item, Member
from desktop_cleaner.hashing import Cache, Hashes
from desktop_cleaner.index import Copy, CopyIndex
from desktop_cleaner.names import (fold, is_meaningless, lab_numbers, same_name, task_number,
                                   topic_words, words)
from desktop_cleaner.settings import Settings
from desktop_cleaner.text import Document, read_document
from desktop_cleaner.vaultmap import Lab, SubjectMap, VaultMap

MAX_VAULT_SIZE = 50 * 2**20
DOCUMENTS = frozenset({".pdf", ".docx", ".pptx", ".odt", ".odp"})
_SOURCES = (".c", ".cc", ".cpp", ".cxx", ".asm", ".s")
_OTHER_LANGUAGES = {".cs", ".go", ".rs", ".kt", ".vb", ".pas", ".swift", ".iss", ".nsi"}
_GENERATED_FOLDERS = {"objects", "listings", "project backups", ".vscode", "build", "debug",
                      "release", "__pycache__"}
_MIN_TEXT = 20      # a shorter text is too little to call two documents the same
_LEFTOVER, _STAY, _PERSONAL = "Leftover", "Keep on the Desktop", "Personal folder"


@dataclass
class Target:
    """What happens to one item. With nothing set it stays on the Desktop."""
    vault: Path | None = None           # copied here
    uni: Path | None = None             # the original moves here...
    personal: Path | None = None        # ...or here...
    leftover: bool = False              # ...or to the leftovers
    replaces: Path | None = None        # vault file that goes to the backup folder first
    members: list[tuple[str, Path]] = field(default_factory=list)   # project files for the vault


@dataclass
class Option:
    label: str
    targets: list[Target]               # one for each item of the proposal


@dataclass
class Proposal:
    items: list[Item]
    situation: str
    reason: str
    options: list[Option]
    question: bool = True
    recommended: int = 0
    label: str = ""
    copies: list[Path] = field(default_factory=list)
    only_copies: list[str] = field(default_factory=list)
    subject: str = ""
    new_folder: Path | None = None      # lab folder to create in the vault; its name is editable

    @property
    def group(self) -> str:
        target = self.options[self.recommended].targets[0]
        if target.vault or target.members:
            return "Vault + UNI" if target.uni else "Vault"
        if target.uni:
            return "UNI"
        return "Leftovers" if target.leftover else "Personal" if target.personal else "Desktop"


def decide(items: list[Item], settings: Settings, index: CopyIndex, vault: VaultMap,
           classifier: Classifier, cache: Cache, beside: Sequence[str] = ()) -> list[Proposal]:
    """`beside`: names of Desktop files that are left alone, such as open ones."""
    return _Decider(items, settings, index, vault, classifier, cache).run(beside)


class _Decider:
    def __init__(self, items, settings, index, vault, classifier, cache):
        self.items: list[Item] = items
        self.settings: Settings = settings
        self.index: CopyIndex = index
        self.vault: VaultMap = vault
        self.classifier: Classifier = classifier
        self.cache: Cache = cache
        self._reserved: dict[str, Path] = {}
        self._subjects: dict[Path, str] = {}
        self._new_folders: dict[tuple, Path] = {}

    def run(self, beside: Sequence[str]) -> list[Proposal]:
        proposals, files = [], []
        names = [item.name for item in self.items if item.kind != "folder"] + list(beside)
        for item in self.items:
            known = self._known(item, names)
            if known:
                proposals.append(known)
            elif item.kind == "file":
                files.append(item)
            else:
                proposals.append(self._container(item))
        proposals += self._files(files)
        for proposal in proposals:
            proposal.subject = self._subjects.get(proposal.items[0].path, "")
        order = {id(item): n for n, item in enumerate(self.items)}
        return sorted(proposals, key=lambda p: min(order[id(i)] for i in p.items))

    # S1-S3

    def _known(self, item: Item, names: list[str]) -> Proposal | None:
        copies, same_bytes = self._copies(item.hashes) if item.hashes else ([], False)
        if copies and item.size:
            options = [self._leftover(item)]
            where = f"{copies[0].path.name} in {self._short(copies[0].path.parent)}"
            if same_bytes:
                options += self._uni_instead(item, copies)
                return Proposal([item], "S1", f"Identical to {where}", options, question=False,
                                copies=[c.path for c in copies])
            label = "Same text, different line endings"
            return Proposal([item], "S2", f"Same text as {where}, only the line endings differ",
                            options, question=False, label=label, copies=[c.path for c in copies])
        junk = _junk_reason(item, names) if item.kind != "folder" else None
        if junk:
            return Proposal([item], "S3", junk, [self._leftover(item)], question=False)
        return None

    def _copies(self, hashes: Hashes) -> tuple[list[Copy], bool]:
        identical = self.index.identical(hashes.sha)
        found = identical or self.index.same_text(hashes.text_sha)
        return sorted(found, key=lambda c: (c.place != "vault", str(c.path))), bool(identical)

    def _uni_instead(self, item: Item, copies: list[Copy]) -> list[Option]:
        if any(copy.place == "uni" for copy in copies):
            return []
        for copy in copies:
            for entry in self.vault.values():
                if not winfs.is_inside(copy.path, entry.folder):
                    continue
                lab = next((x for x in entry.labs if winfs.is_inside(copy.path, x.folder)), None)
                numbers = lab_numbers(copy.path.name, entry.subject.lab_words)
                number = lab.number if lab else numbers.pop() if len(numbers) == 1 else None
                if entry.is_recent(number):
                    folder = self._uni_folder(entry, number, lab.variant if lab else "", None)
                    return [Option("UNI", [Target(uni=self._free(folder / item.name, item))])]
        return []

    # S4-S6: folders and ZIPs

    def _container(self, item: Item) -> Proposal:
        members = item.members()
        unknown = [m for m in members if not self._copies(m.hashes)[0]]
        if item.problem:
            return self._unclear(item, f"Its contents could not be checked: {item.problem}",
                                 self._guess_container(item, members))
        if not unknown and item.has_shortcut:
            return self._unclear(item, "Every file has a copy, but there is a shortcut inside",
                                 Guess())
        if not unknown:
            reason = ("Every file in it is already in the vault or UNI" if members
                      else "Empty " + ("folder" if item.kind == "folder" else "ZIP"))
            copies = list(dict.fromkeys(self._copies(m.hashes)[0][0].path for m in members))
            return Proposal([item], "S4", reason, [self._leftover(item)], question=False,
                            copies=copies)
        guess = self._guess_container(item, members)
        only = [m.name for m in unknown]
        if item.project:
            return self._project(item, unknown, guess, only)
        reason = f"{len(only)} of {len(members)} files exist nowhere else"
        twins = [i.name for i in self.items if i is not item and i.kind != "file"
                 and {m.hashes.sha for m in i.members()} == {m.hashes.sha for m in members}]
        if twins:
            reason += f". The same files are in {', '.join(twins)} on the Desktop"
        options = []
        if guess.subject:
            options.append(Option("UNI", [Target(uni=self._uni_place(item, guess))]))
        options += [self._personal(item), self._stay(item), self._leftover(item)]
        return Proposal([item], "S6", reason, options, label="Only copy", only_copies=only)

    def _project(self, item: Item, unknown: list[Member], guess: Guess, only: list[str]):
        rest = [self._stay(item), self._leftover(item)]
        if not guess.subject:
            return Proposal([item], "S5", "Project folder. The subject is not clear",
                            [self._personal(item), *rest], label="Only copy", only_copies=only)
        uni = self._uni_place(item, guess)
        entry, new_folder, options = self.vault[guess.subject], None, []
        if guess.lab is not None:
            folders = [lab.folder for lab in entry.labs_for(guess.lab, guess.variant)][:3]
            if not folders:
                new_folder = self._new_lab_folder(entry, guess, [item])
            for folder in folders or [new_folder]:
                members = [(m.name, self._free(folder / PurePath(m.name), item))
                           for m in unknown if _belongs_in_vault(m)]
                where = folder.name if len(folders) > 1 else "the vault"
                if members:
                    options.append(Option(f"UNI, code to {where}",
                                          [Target(uni=uni, members=members)]))
        reason = f"Project folder. {guess.reason}"
        if not options:
            reason += ". Nothing from it is proposed for the vault"
            new_folder = None
        elif len(options) > 1:
            reason += f". The vault has {len(options)} folders for this lab"
        options.append(Option("UNI", [Target(uni=uni)]))
        return Proposal([item], "S5", reason, options + rest, label="Only copy", only_copies=only,
                        new_folder=new_folder)

    def _guess_container(self, item: Item, members: list[Member]) -> Guess:
        texts = []
        for member in members[:40]:
            if member.size < 2**20 and PurePath(member.name).suffix.lower() in CODE | {".txt"}:
                texts.append(read_document(member.name, item.read(member)).text)
        name = item.path.stem if item.kind == "zip" else item.name
        guess = self.classifier.guess(name, Document(bool(texts), None, "\n".join(texts)))
        self._subjects[item.path] = guess.subject or ""
        return guess

    def _uni_place(self, item: Item, guess: Guess) -> Path:
        entry = self.vault[guess.subject]
        folder = entry.uni_folder
        if guess.lab is not None and entry.subject.uni_lab_folders:
            known = any((x.number, x.variant) == (guess.lab, guess.variant) for x in entry.uni_labs)
            # A project called LAB4 is itself the folder of a lab that UNI does not have yet.
            is_lab = item.kind == "folder" and lab_numbers(item.name, entry.subject.lab_words)
            if known or not is_lab:
                folder = self._uni_folder(entry, guess.lab, guess.variant, None)
        return self._free(folder / item.name, item)

    # S7-S13: single files

    def _files(self, files: list[Item]) -> list[Proposal]:
        guesses = {id(i): self.classifier.guess(i.name, self.cache.document(i.path)) for i in files}
        self._subjects |= {i.path: guesses[id(i)].subject or "" for i in files}
        proposals, rest, new_labs = [], [], defaultdict(list)
        for item in files:
            guess = guesses[id(item)]
            special = self._too_big(item, guess) or self._same_name(item, guess)
            proposals += [special] if special else []
            rest += [] if special else [item]
        groups, rest = self._document_groups(rest, guesses)
        # Files that need no question choose their names first.
        rest.sort(key=lambda i: not guesses[id(i)].clear)
        for item in rest:
            guess = guesses[id(item)]
            if self._needs_new_lab(guess):
                new_labs[guess.subject, guess.lab, guess.variant].append(item)
            elif guess.clear:
                name = self._better_name(item, guess, self.vault[guess.subject])
                proposals.append(self._same_name(item, guess, name)
                                 or self._university(item, guess))
            elif guess.university or _is_screenshot(item):
                proposals.append(self._unclear(item, guess.reason, guess))
            else:
                proposals.append(Proposal(
                    [item], "S12", guess.reason,
                    [self._personal(item), self._stay(item), self._leftover(item)]))
        for (subject, _, _), items in new_labs.items():
            proposals.append(self._new_lab(self.vault[subject], items, guesses))
        return proposals + [build() for build in groups]

    def _too_big(self, item: Item, guess: Guess) -> Proposal | None:
        if item.size <= MAX_VAULT_SIZE:
            return None
        reason = f"{item.size / 2**20:.0f} MB is too big for the vault"
        options = [self._personal(item), self._stay(item), self._leftover(item)]
        if guess.subject:
            options.insert(0, Option("UNI", [Target(uni=self._uni_place(item, guess))]))
        return Proposal([item], "S7", f"{reason}. {guess.reason}", options, question=not guess.clear)

    def _same_name(self, item: Item, guess: Guess, name: str = "") -> Proposal | None:
        name = name or item.name
        if guess.clear and not self._needs_new_lab(guess):
            folders = {f for f, _ in self._vault_folders(guess)}
            found = [c for c in self.index.files if c.path.parent in folders]
        else:
            found = [c for c in self.index.files if c.place == "vault"]
        found = [c for c in found if same_name(c.path.name, name)]
        if len({c.path.parent for c in found}) != 1:
            return None
        old = max(found, key=lambda c: (fold(c.path.name) == fold(name), c.mtime))
        newer = item.mtime > old.mtime
        reason = (f"There is another version in {self._short(old.path.parent)}. Desktop: "
                  f"{_date(item.mtime)}, {_size(item.size)}. Vault: {_date(old.mtime)}, "
                  f"{_size(old.size)}. The {'Desktop' if newer else 'vault'} file is newer")
        entry = next((e for e in self.vault.values() if winfs.is_inside(old.path, e.folder)), None)
        lab = next((x for x in entry.labs if winfs.is_inside(old.path, x.folder)), None) \
            if entry else None
        number = lab.number if lab else guess.lab
        uni = None
        if entry and entry.is_recent(number):
            folder = self._uni_folder(entry, number, lab.variant if lab else guess.variant, None)
            uni = self._free(folder / name, item)
        leftover = uni is None
        options = [
            Option("Replace", [Target(vault=old.path, replaces=old.path, uni=uni,
                                      leftover=leftover)]),
            Option("Keep both", [Target(vault=self._free(old.path, item), uni=uni,
                                        leftover=leftover)]),
            self._leftover(item), self._stay(item)]
        # Git sets vault dates when it syncs, so "older" is a hint too weak to drop a version.
        return Proposal([item], "S8", reason, options, recommended=0 if newer else 1,
                        copies=[old.path])

    def _document_groups(self, files, guesses) -> tuple[list[Callable[[], Proposal]], list[Item]]:
        documents = {id(i): self.cache.document(i.path) for i in files
                     if i.path.suffix.lower() in DOCUMENTS}
        groups = defaultdict(list)
        for item in files:
            document = documents.get(id(item))
            has_text = document and document.readable and len(document.text) >= _MIN_TEXT
            groups[(item.path.suffix.lower(), document.text_key) if has_text
                   else item.hashes.sha].append(item)
        in_vault = {}
        for copy in self.index.files:
            if copy.path.suffix.lower() in DOCUMENTS and documents:
                document = self.cache.document(copy.path)
                if document.readable and len(document.text) >= _MIN_TEXT:
                    in_vault.setdefault((copy.path.suffix.lower(), document.text_key), copy)
        unreadable = [i for i in files if i.path.suffix.lower() == ".pdf"
                      and not documents[id(i)].readable]
        proposals, used = [], set()
        for key, items in groups.items():
            copy = in_vault.get(key)
            if copy:
                proposals.append(partial(self._same_as_vault, items, copy))
            elif len(items) > 1:
                scans = [i for i in unreadable if i not in items and id(i) not in used
                         and self._possibly_same(i, items, guesses, documents)]
                proposals.append(partial(self._same_documents, items, scans, guesses))
                items = items + scans
            else:
                continue
            used |= {id(i) for i in items}
        return proposals, [i for i in files if id(i) not in used]

    def _possibly_same(self, scan: Item, items: list[Item], guesses, documents) -> bool:
        lab = guesses[id(scan)].lab
        return lab is not None and any(
            guesses[id(i)].lab == lab and id(i) in documents
            and documents[id(i)].pages == documents[id(scan)].pages for i in items)

    def _same_as_vault(self, items: list[Item], copy: Copy) -> Proposal:
        reason = (f"Same text as {copy.path.name} in {self._short(copy.path.parent)}, but not the "
                  "same file. Pictures may differ")
        return Proposal(
            items, "S9", reason,
            [Option("Leftover, keep the other copy", [Target(leftover=True) for _ in items]),
             Option(_STAY, [Target() for _ in items])], copies=[copy.path])

    def _same_documents(self, items: list[Item], scans: list[Item], guesses) -> Proposal:
        everything = items + scans
        # The guess is shared: one of the names may say more than the others.
        guess = max((guesses[id(i)] for i in items), key=lambda g: (g.clear, g.lab is not None))
        options, claimed = [], set()
        for kept in everything:
            # Only one of them is kept, so all may claim the same name.
            for path in [p for p, owner in self._reserved.items()
                         if owner in {i.path for i in everything}]:
                claimed.add(path)
                del self._reserved[path]
            place = self._university(kept, guess).options[0].targets[0] \
                if guess.clear and not self._needs_new_lab(guess) \
                and len(self._vault_folders(guess)) == 1 else Target()
            options.append(Option(f"Keep {kept.name}", [
                place if i is kept else Target(leftover=True) for i in everything]))
        self._reserved |= dict.fromkeys(claimed, everything[0].path)
        options.append(Option("Keep all on the Desktop", [Target() for _ in everything]))
        best = max(range(len(items)), key=lambda n: (
            not is_meaningless(items[n].name), items[n].mtime, items[n].size))
        same = len({i.hashes.sha for i in items}) == 1
        reason = (f"{' and '.join(i.name for i in items)} "
                  + ("are identical" if same else "have the same text. Pictures may differ"))
        if scans:
            reason += (f". {' and '.join(i.name for i in scans)} is possibly the same: the app "
                       "could not read it, but the lab and the number of pages match")
        return Proposal(everything, "S9", reason, options, recommended=best)

    def _needs_new_lab(self, guess: Guess) -> bool:
        if not guess.clear or guess.lab is None:
            return False
        entry = self.vault[guess.subject]
        return not (entry.labs_for(guess.lab, guess.variant)
                    or (guess.purpose == "material" and entry.materials))

    def _vault_folders(self, guess: Guess) -> list[tuple[Path, Lab | None]]:
        entry = self.vault[guess.subject]
        if guess.purpose == "material" and entry.materials:
            return [(entry.materials, None)]
        if guess.lab is None:
            return [(entry.materials or entry.folder, None)]
        return [(lab.folder_for_task(guess.task), lab)
                for lab in entry.labs_for(guess.lab, guess.variant)]

    def _university(self, item: Item, guess: Guess) -> Proposal:
        """S10. Several folders for one lab make it a question."""
        entry = self.vault[guess.subject]
        # Teaching material without a lab number arrives for the lab that is going on now.
        number = guess.lab if guess.lab is not None else max(
            (lab.number for lab in entry.labs), default=None) \
            if entry.subject.order == "number" else None
        folders = self._vault_folders(guess)
        uni_folders = [Lab(number, guess.variant, f).folder_for_task(guess.task)
                       for f in entry.uni_folders(number, guess.variant)] \
            if entry.is_recent(number) else [None]
        name = self._better_name(item, guess, entry)
        options = []
        for folder, _ in folders:
            for uni_folder in uni_folders:
                uni = self._free(uni_folder / name, item) if uni_folder else None
                label = "Vault + UNI" if uni else "Vault"
                if len(uni_folders) > 1:
                    label = f"UNI {uni_folder.name}"
                if len(folders) > 1:
                    label = folder.name + (f", {label}" if len(uni_folders) > 1 else "")
                options.append(Option(label, [Target(
                    vault=self._free(folder / name, item), uni=uni, leftover=uni is None)]))
        if len(options) == 1:
            return Proposal([item], "S10", guess.reason, options, question=False)
        options = options[:3] + [self._stay(item)]
        where, count = ("The vault", len(folders)) if len(folders) > 1 else ("UNI", len(uni_folders))
        return Proposal([item], "S13", f"{where} has {count} folders for this lab", options)

    def _new_lab(self, entry: SubjectMap, items: list[Item], guesses) -> Proposal:
        guess = guesses[id(items[0])]
        folder = self._new_lab_folder(entry, guess, items)
        targets, uni_only = [], []
        for item in items:
            name = self._better_name(item, guesses[id(item)], entry)
            uni = self._free(self._uni_folder(entry, guess.lab, guess.variant, None) / name, item) \
                if entry.is_recent(guess.lab) else None
            targets.append(Target(vault=self._free(folder / name, item), uni=uni,
                                  leftover=uni is None))
            uni_only.append(Target(uni=uni))
        options = [Option("Create the folder", targets)]
        if entry.is_recent(guess.lab):
            options.append(Option("UNI", uni_only))
        options.append(Option(_STAY, [Target() for _ in items]))
        return Proposal(items, "S11", f"The vault has no folder for lab {guess.lab} of "
                        f"{entry.name} yet", options, new_folder=folder)

    def _new_lab_folder(self, entry: SubjectMap, guess: Guess, items: list[Item]) -> Path:
        key = (entry.name, guess.lab, guess.variant)
        if key not in self._new_folders:
            self._new_folders[key] = self._suggest_lab_folder(entry, guess, items)
        return self._new_folders[key]

    def _suggest_lab_folder(self, entry: SubjectMap, guess: Guess, items: list[Item]) -> Path:
        word = entry.subject.lab_words[0]
        name = f"{word} {guess.lab}" + (f" {guess.variant.upper()}" if guess.variant else "")
        for item in items:
            stem = item.path.stem if item.kind != "folder" else item.name
            topic = [w for w in words(stem) if fold(w) in topic_words(stem)
                     and fold(w) not in {fold(a) for a in (entry.name, entry.subject.uni)}
                     and w.casefold() != "pd"]
            if topic:
                return entry.folder / f"{name} - {' '.join(topic)}"
        return entry.folder / name

    def _unclear(self, item: Item, reason: str, guess: Guess) -> Proposal:
        options = []
        if guess.subject and guess.lab is not None and item.kind == "file":
            sure = replace(guess, clear=True)
            if not self._needs_new_lab(sure):
                options = [o for o in self._university(item, sure).options
                           if o.targets[0].vault][:2]
        elif guess.subject:
            options = [Option("UNI", [Target(uni=self._uni_place(item, guess))])]
        recommended = 0 if options and guess.lab is not None else len(options)
        if item.kind != "file" and guess.subject:
            recommended = 0
        options += [self._stay(item), self._personal(item), self._leftover(item)]
        return Proposal([item], "S13", reason, options, recommended=recommended)

    # Destinations

    def _leftover(self, item: Item) -> Option:
        return Option(_LEFTOVER, [Target(leftover=True)])

    def _stay(self, item: Item) -> Option:
        return Option(_STAY, [Target()])

    def _personal(self, item: Item) -> Option:
        path = self._free(self.settings.personal / item.name, item)
        return Option(_PERSONAL, [Target(personal=path)])

    def _uni_folder(self, entry: SubjectMap, number: int, variant: str, task: int | None) -> Path:
        folder = entry.uni_folders(number, variant)[0]
        return Lab(number, variant, folder).folder_for_task(task)

    def _free(self, path: Path, item: Item) -> Path:
        """`path`, or a numbered name when it is taken on disk or by another item of this plan."""
        candidate, number = path, 1
        while True:
            owner = self._reserved.get(os.path.normcase(candidate), item.path)
            if owner == item.path and not os.path.lexists(winfs.long(candidate)):
                self._reserved[os.path.normcase(candidate)] = item.path
                return candidate
            number += 1
            stem, suffix = (path.name, "") if item.kind == "folder" and path.name == item.name \
                else (path.stem, path.suffix)
            candidate = path.with_name(f"{stem} ({number}){suffix}")

    def _better_name(self, item: Item, guess: Guess, entry: SubjectMap) -> str:
        name = item.name
        if (item.path.suffix.lower() not in DOCUMENTS or not is_meaningless(name)
                or entry.name in words(name)):
            return name
        if guess.lab is not None:
            like = self._name_of_neighbour(item, guess, entry)
            if like:
                return like
            word = {"report": "Sprawozdanie", "task": "Zadanie"}.get(guess.purpose)
            if word:
                task = f" zad{guess.task}" if guess.task else ""
                return f"{word} {entry.subject.lab_words[0]}{guess.lab}{task}{item.path.suffix}"
        title = _title(self.cache.document(item.path).text)
        return f"{title}{item.path.suffix}" if title else name

    def _name_of_neighbour(self, item: Item, guess: Guess, entry: SubjectMap) -> str | None:
        """The name a file of the same purpose has in the closest earlier lab, renumbered."""
        for lab in sorted(entry.labs, key=lambda x: -x.number):
            if lab.number >= guess.lab or guess.task:
                continue
            for copy in self.index.files:
                name = copy.path.name
                if (winfs.is_inside(copy.path, lab.folder) and not task_number(name)
                        and copy.path.suffix.lower() == item.path.suffix.lower()
                        and lab_numbers(name, entry.subject.lab_words) == {lab.number}
                        and self.classifier.guess(name).purpose == guess.purpose):
                    return re.sub(rf"(?<!\d)0?{lab.number}(?!\d)", str(guess.lab), name, count=1)
        return None

    def _short(self, path: Path) -> str:
        for label, root in (("vault", self.settings.vault), ("UNI", self.settings.uni)):
            if winfs.is_inside(path, root):
                inside = path.relative_to(root)
                return f"{label} {inside}" if inside.parts else label
        return str(path)


def _junk_reason(item: Item, names: list[str]) -> str | None:
    if item.size == 0:
        return "Empty file"
    stem, suffix = item.path.stem, item.path.suffix.lower()
    if suffix in (".exe", ".o"):
        for name in names:
            other = PurePath(name)
            if other.suffix.lower() in _SOURCES and other.stem.casefold() == stem.casefold():
                return f"Built from {name}, which is beside it"
    if suffix in (".msi", ".msix"):
        return "Program installer"
    if suffix == ".exe" and re.search("setup|install", fold(stem)) \
            and not any(_may_be_source(PurePath(name), stem) for name in names):
        return "Program installer"
    return None


def _may_be_source(path: PurePath, program: str) -> bool:
    return path.suffix.lower() in CODE | _OTHER_LANGUAGES and (
        fold(path.stem) == fold(program) or re.search("setup|install", fold(path.stem)) is not None)


def _belongs_in_vault(member: Member) -> bool:
    path = PurePath(member.name)
    if member.size > MAX_VAULT_SIZE or member.archive:
        return False
    if any(part.casefold() in _GENERATED_FOLDERS for part in path.parts[:-1]):
        return False
    return path.suffix.lower() in CODE | IMAGES | DOCUMENTS | {".txt", ".md"}


def _is_screenshot(item: Item) -> bool:
    return (item.path.suffix.lower() in IMAGES
            and re.search("screenshot|zrzut|ekran", fold(item.name)) is not None)


def _title(text: str) -> str:
    line = next((x.strip() for x in text.splitlines() if len(x.strip()) >= 4), "")
    line = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", line)
    return re.sub(r"\s+", " ", line)[:60].strip(" .")


def _date(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")


def _size(size: int) -> str:
    return f"{size / 2**20:.1f} MB" if size >= 2**20 else f"{max(size, 1) / 2**10:.1f} KB"
