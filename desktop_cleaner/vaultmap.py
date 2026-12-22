"""Where each subject keeps its labs in the vault and in UNI."""

import re
from dataclasses import dataclass, field
from pathlib import Path

from desktop_cleaner import winfs
from desktop_cleaner.names import fold, lab_numbers, task_number, variant
from desktop_cleaner.settings import Settings, Subject

_MATERIALS = "materialy"
_RECENT = 2


@dataclass(frozen=True)
class Lab:
    number: int
    variant: str
    folder: Path

    def folder_for_task(self, task: int | None) -> Path:
        exact = [f for f in _folders(self.folder)
                 if task and re.fullmatch(rf"zad(?:anie)?[\s_-]*0?{task}", fold(f.name))]
        return exact[0] if len(exact) == 1 else self.folder

    @property
    def tasks(self) -> list[Path]:
        return [f for f in _folders(self.folder) if task_number(f.name)]


@dataclass(frozen=True)
class Row:
    line: int
    cells: list[str]


@dataclass
class SubjectMap:
    subject: Subject
    folder: Path
    uni_folder: Path
    index_note: Path
    materials: Path | None = None
    labs: list[Lab] = field(default_factory=list)
    uni_labs: list[Lab] = field(default_factory=list)
    rows: list[Row] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.subject.name

    def labs_for(self, number: int, variant: str = "") -> list[Lab]:
        return [lab for lab in self.labs if (lab.number, lab.variant) == (number, variant)]

    def row_number(self, row: Row) -> int | None:
        cell = row.cells[0]
        if cell.isdecimal():
            return int(cell)
        numbers = lab_numbers(cell, self.subject.lab_words)
        return numbers.pop() if len(numbers) == 1 else None

    def is_recent(self, number: int | None) -> bool:
        if number is None:
            return False
        if self.subject.order == "index":
            listed = list(dict.fromkeys(n for n in map(self.row_number, self.rows) if n))
            return number not in listed or number in listed[-_RECENT:]
        latest = sorted({lab.number for lab in self.labs})[-_RECENT:]
        return number in latest or not latest or number > latest[-1]

    def uni_folders(self, number: int, variant: str = "") -> list[Path]:
        """Matching folders in UNI, or the one that would be created."""
        if not self.subject.uni_lab_folders:
            return [self.uni_folder]
        found = [lab.folder for lab in self.uni_labs
                 if (lab.number, lab.variant) == (number, variant)]
        return found or [self.uni_folder / self._new_uni_name(number, variant)]

    def _new_uni_name(self, number: int, variant: str) -> str:
        plain = [lab for lab in self.uni_labs if not lab.variant]
        if not plain:
            return f"Lab{number}{variant}"
        example = max(plain, key=lambda lab: lab.number).folder.name
        return re.sub(r"\d+", str(number), example, count=1) + variant


class VaultMap(dict):
    """Subject name -> SubjectMap."""

    @classmethod
    def build(cls, settings: Settings) -> "VaultMap":
        result = cls()
        for subject in settings.subjects:
            folder = settings.vault / subject.vault
            uni_folder = settings.uni / subject.uni
            entry = SubjectMap(subject, folder, uni_folder, folder / subject.index)
            entry.materials = next(
                (f for f in _folders(folder) if fold(f.name) == _MATERIALS), None)
            entry.labs = _labs(folder, subject)
            entry.uni_labs = _labs(uni_folder, subject)
            entry.rows = table_rows(_read(entry.index_note))
            result[subject.name] = entry
        return result


def table_rows(text: str) -> list[Row]:
    rows = []
    for number, line in enumerate(text.splitlines()):
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.removesuffix("|"))[1:]]
        if cells and not all(re.fullmatch(r":?-+:?", c) for c in cells):
            rows.append(Row(number, cells))
    return rows


def _labs(folder: Path, subject: Subject) -> list[Lab]:
    labs = []
    for entry in _folders(folder):
        numbers = lab_numbers(entry.name, subject.lab_words)
        if len(numbers) == 1:
            labs.append(Lab(numbers.pop(), variant(entry.name), entry))
    return labs


def _folders(folder: Path) -> list[Path]:
    try:
        entries = sorted(Path(winfs.long(folder)).iterdir())
    except FileNotFoundError:
        return []
    return [winfs.plain(e) for e in entries if e.is_dir() and not e.name.startswith(".")]


def _read(note: Path) -> str:
    try:
        return Path(winfs.long(note)).read_text("utf-8")
    except (FileNotFoundError, UnicodeDecodeError):
        return ""
