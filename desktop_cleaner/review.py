"""What the owner decides about a plan, without any window."""

import os
import re
from collections import Counter
from dataclasses import replace
from pathlib import Path

from desktop_cleaner import ops, winfs
from desktop_cleaner.cleanup import Choice, newest_replacements
from desktop_cleaner.decide import MAX_VAULT_SIZE, Option, Proposal, Target
from desktop_cleaner.desktop import Item
from desktop_cleaner.plan import Plan
from desktop_cleaner.remember import Memory
from desktop_cleaner.settings import Settings

GROUPS = ("Vault + UNI", "Vault", "UNI", "Personal", "Leftovers", "Desktop")
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)


def name_problem(name: str) -> str:
    if not name.strip():
        return "The name is empty"
    found = re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
    if found:
        return f"Windows does not allow the character {found.group()!r} in a name"
    if name[-1] in " .":
        return "A name can't end with a space or a dot"
    if _RESERVED.fullmatch(name):
        return "Windows keeps this name for itself"
    return "The name is too long" if len(name) > 200 else ""


def folder_problem(name: str) -> str:
    if name.startswith("."):
        return "A folder name can't start with a dot: Obsidian hides such folders"
    return name_problem(name)


class Card:
    """One proposal and the answer to it."""

    def __init__(self, proposal: Proposal, settings: Settings, usual: int | None = None,
                 folders: dict[Path, str] | None = None):
        self.proposal, self._settings = proposal, settings
        self.options = list(proposal.options)
        self.recommended = proposal.recommended if usual is None else usual
        self.remember = False
        self.remembered = usual is not None and _may_answer(proposal, usual)
        self.is_question = proposal.question and not self.remembered
        self.chosen: int | None = None if self.is_question else self.recommended
        self.skipped = False
        self._before_skip = self.chosen
        self._name: str | None = None
        # Edited names of new lab folders. All cards of one lab share them.
        self._folders = {} if folders is None else folders
        self._add_options()

    def _add_options(self) -> None:
        """Any destination can be chosen, also when the app was sure of another one."""
        if len(self.proposal.items) > 1:
            return
        item = self.proposal.items[0]
        for label, target in (
                ("Personal folder", Target(personal=self._settings.personal / item.name)),
                ("Leftover", Target(leftover=True)),
                ("Keep on the Desktop", Target())):
            if label not in [o.label for o in self.options]:
                self.options.append(Option(label, [target]))

    # Answering

    def choose(self, option: int) -> None:
        self.chosen, self.skipped = option, False
        self._name = None

    def skip(self) -> None:
        self._before_skip = self.chosen
        self.chosen, self.skipped = None, True

    def restore(self) -> None:
        """Takes back `skip`, keeping the answer and the edited names."""
        self.chosen, self.skipped = self._before_skip, False

    @property
    def answered(self) -> bool:
        return self.chosen is not None or self.skipped

    def send_to(self, folder: Path) -> str:
        """Any folder in the vault, UNI or the personal folder. Returns why it can't be used."""
        if len(self.proposal.items) > 1:
            return "These files share one answer"
        item, folder = self.proposal.items[0], Path(folder)
        inside = [part.casefold() for part in folder.parts]
        if winfs.is_inside(folder, self._settings.vault):
            if {".git", ".obsidian", ".trash"} & set(inside):
                return "This folder belongs to Git or Obsidian"
            if item.kind == "folder":
                return "A whole folder can't go to the vault"
            if item.size > MAX_VAULT_SIZE:
                return "The file is too big for the vault"
            uni = next((o.targets[0].uni for o in self.proposal.options if o.targets[0].uni), None)
            target = Target(vault=folder / item.name, uni=uni, leftover=uni is None)
        elif winfs.is_inside(folder, self._settings.uni):
            target = Target(uni=folder / item.name)
        elif winfs.is_inside(folder, self._settings.personal):
            target = Target(personal=folder / item.name)
        else:
            return "Choose a folder in the vault, UNI or the personal folder"
        self.options = [o for o in self.options if not o.label.startswith("Other folder")]
        self.options.append(Option(f"Other folder: {folder.name}", [target]))
        self.choose(len(self.options) - 1)
        return ""

    @property
    def can_remember(self) -> bool:
        return self.chosen is not None and self.chosen < len(self.proposal.options)

    # Names

    @property
    def _renamed_item(self) -> int | None:
        """The one file that gets a new place, if its name is free to choose."""
        if self.chosen is None:
            return None
        placed = [n for n, t in enumerate(self.options[self.chosen].targets)
                  if t.vault or t.uni or t.personal]
        if len(placed) != 1 or self.proposal.items[placed[0]].kind == "folder" \
                or self.options[self.chosen].targets[placed[0]].replaces:
            return None
        return placed[0]

    @property
    def can_rename(self) -> bool:
        return self._renamed_item is not None

    @property
    def name(self) -> str:
        if self._name is not None:
            return self._name
        target = self.options[self.chosen].targets[self._renamed_item]
        return (target.vault or target.uni or target.personal).name

    def rename(self, name: str) -> None:
        self._name = name

    @property
    def creates_folder(self) -> bool:
        return self.chosen is not None and _creates_folder(self.proposal, self.options[self.chosen])

    @property
    def folder_name(self) -> str:
        """The lab folder this answer creates in the vault."""
        folder = self.proposal.new_folder
        return self._folders.get(folder, folder.name) if self.creates_folder else ""

    def rename_folder(self, name: str) -> None:
        self._folders[self.proposal.new_folder] = name

    @property
    def problem(self) -> str:
        if self.chosen is None:
            return ""
        if self.creates_folder and folder_problem(self.folder_name):
            return folder_problem(self.folder_name)
        if self._name is not None and self.can_rename:
            suffix = self.proposal.items[self._renamed_item].path.suffix
            if name_problem(self._name):
                return name_problem(self._name)
            if Path(self._name).suffix.casefold() != suffix.casefold():
                return f"The name must end with {suffix}" if suffix else "The name can't have a dot"
        for target in self.targets:
            for path in _vault_paths(target):
                if path != target.replaces and ops.exists(path):
                    return f"The vault already has {path.name} in {path.parent.name}"
            # The plan has already dealt with the names it proposed itself.
            if self._name is not None or self.chosen >= len(self.proposal.options):
                for place, path in (("UNI", target.uni), ("The personal folder", target.personal)):
                    if path and ops.exists(path):
                        return f"{place} already has {path.name} in {path.parent.name}"
        return ""

    # The result

    @property
    def targets(self) -> list[Target]:
        """The chosen places with the edited names."""
        return self.targets_of(self.chosen)

    def targets_of(self, option: int) -> list[Target]:
        targets = list(self.options[option].targets)
        old = self.proposal.new_folder
        if old in self._folders and not folder_problem(self._folders[old]):
            new = old.with_name(self._folders[old])

            def moved(path: Path | None) -> Path | None:
                return new / path.relative_to(old) if path and winfs.is_inside(path, old) else path

            targets = [replace(t, vault=moved(t.vault), members=[
                (name, moved(place)) for name, place in t.members]) for t in targets]
        number = self._renamed_item if option == self.chosen else None
        if self._name is not None and number is not None and not name_problem(self._name):
            t = targets[number]
            targets[number] = replace(t, **{
                field: getattr(t, field).with_name(self._name)
                for field in ("vault", "uni", "personal") if getattr(t, field)})
        return targets

    @property
    def group(self) -> str:
        if self.chosen is None:
            return "Desktop"
        places = {_group(t) for t in self.options[self.chosen].targets}
        return next(g for g in GROUPS if g in places)

    def choice(self) -> Choice:
        if self.chosen is None:
            return Choice(self.proposal, None)
        if self.problem:
            raise ValueError(self.problem)
        answered = replace(self.proposal, recommended=0, options=[
            Option(self.options[self.chosen].label, self.targets)])
        changed = not self.proposal.question and self.chosen != self.proposal.recommended
        return Choice(answered, 0, by_owner=changed)


def _creates_folder(proposal: Proposal, option: Option) -> bool:
    return proposal.new_folder is not None and any(
        winfs.is_inside(path, proposal.new_folder) for t in option.targets
        for path in _vault_paths(t))


def _vault_paths(target: Target) -> list[Path]:
    return ([target.vault] if target.vault else []) + [place for _, place in target.members]


def _group(target: Target) -> str:
    if target.vault or target.members:
        return "Vault + UNI" if target.uni else "Vault"
    if target.uni:
        return "UNI"
    return "Personal" if target.personal else "Leftovers" if target.leftover else "Desktop"


def _may_answer(proposal: Proposal, option: int) -> bool:
    """Whether a remembered answer may stand in for the owner, or only be suggested."""
    chosen = proposal.options[option]
    if any(t.leftover and not t.vault for t in chosen.targets):
        return False
    if _creates_folder(proposal, chosen):
        return False        # every new lab is asked about once
    if any(t.replaces for t in chosen.targets):
        # Replacing is recommended only when the Desktop file is newer.
        return option == proposal.recommended
    return True


class Review:
    def __init__(self, plan: Plan, settings: Settings, memory: Memory | None = None):
        self.plan, self._memory = plan, memory
        self.cards: list[Card] = []
        folders: dict[Path, str] = {}
        for proposal in plan.proposals:
            usual = memory.find(proposal) if memory and proposal.question else None
            if usual is not None and proposal.options[usual].targets[0].replaces \
                    and not _may_answer(proposal, usual):
                usual = None
            self.cards.append(Card(proposal, settings, usual, folders))

    @property
    def questions(self) -> list[Card]:
        return [c for c in self.cards if c.is_question]

    @property
    def ready(self) -> list[Card]:
        return [c for c in self.cards if not c.is_question]

    @property
    def unanswered(self) -> int:
        return sum(not c.answered for c in self.cards)

    @property
    def can_clean(self) -> bool:
        return (self.unanswered == 0 and self.moving > 0
                and not any(self.problem(c) for c in self.cards))

    def _overruled(self) -> list[Item]:
        pairs = [(item, target) for c in self.cards if c.chosen is not None
                 for item, target in zip(c.proposal.items, c.targets, strict=True)]
        newest = newest_replacements(pairs)
        return [i for i, t in pairs if t.replaces and newest[t.replaces] is not i]

    @property
    def moving(self) -> int:
        """How many Desktop items the cleanup will move."""
        return sum(t != Target() for c in self.cards if c.chosen is not None
                   for t in c.targets) - len(self._overruled())

    @property
    def may_write_vault(self) -> bool:
        return any(_vault_paths(t) for c in self.cards for o in c.options for t in o.targets)

    def note(self, card: Card) -> str:
        if any(item is i for i in self._overruled() for item in card.proposal.items):
            return "A newer file replaces the same vault file, so this one will stay on the Desktop"
        return ""

    def problem(self, card: Card) -> str:
        if card.chosen is None or card.problem:
            return card.problem
        used = Counter(key for c in self.cards if c.chosen is not None for key in _places(c))
        if any(used[key] > 1 for key in _places(card)):
            return "This and another file would get the same name in the same folder"
        return ""

    def choices(self) -> list[Choice]:
        return [card.choice() for card in self.cards]

    def save_answers(self) -> None:
        for card in self.cards:
            if card.remember and card.can_remember and self._memory:
                self._memory.add(card.proposal, card.options[card.chosen])


def _places(card: Card) -> list[str]:
    # Several files may replace one vault file: the cleanup takes the newest.
    return [os.path.normcase(path) for target in card.targets
            for path in ([] if target.replaces else _vault_paths(target))
            + [p for p in (target.uni, target.personal) if p]]
