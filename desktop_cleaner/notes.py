"""Adds links to the lab tables in the index notes. Changes only the one cell it must."""

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from desktop_cleaner import winfs
from desktop_cleaner.names import fold, lab_numbers, nfc, task_number, variant
from desktop_cleaner.settings import Settings, Subject

_FILE_COLUMNS = {"pliki", "kod", "files", "code"}
_PIPE = r"(?<!\\)\|"


@dataclass(frozen=True)
class LinkRequest:
    path: str                   # as Obsidian writes it: from its root, with "/"
    lab: int
    variant: str = ""
    task: int | None = None
    report: bool = False


def add_links(text: str, requests: list[LinkRequest],
              lab_words: list[str]) -> tuple[str, list[LinkRequest]]:
    """Returns the new text and the links that found no place."""
    lines, missing = text.split("\n"), []
    for request in requests:
        if _is_linked(text, request.path):
            continue
        rows = _matching_rows(lines, request, lab_words)
        number, header = rows[0] if len(rows) == 1 else (None, None)
        if number is not None and _is_linked(lines[number], PurePosixPath(request.path).name):
            continue        # a short link in the right row
        line = _with_link(lines[number], header, request) if number is not None else None
        if line is None or re.search(r"[#^\[\]|]", request.path):
            missing.append(request)
        else:
            lines[number] = line
    return "\n".join(lines), missing


def _is_linked(text: str, path: str) -> bool:
    targets = re.findall(r"\[\[([^\]|\\#]+)", nfc(text))
    return nfc(path).casefold() in {t.strip().casefold() for t in targets}


def _cells(line: str) -> list[str] | None:
    """Cells with their spaces. The parts outside the first and last pipe are not included."""
    if not line.strip().startswith("|"):
        return None
    parts = re.split(_PIPE, line.rstrip("\r "))
    return parts[1:-1] if parts[-1].strip() == "" else parts[1:]


def _matching_rows(lines, request, lab_words) -> list[tuple[int, list[str]]]:
    rows, header = [], None
    for number, line in enumerate(lines):
        cells = _cells(line)
        if not cells:
            header = None
        elif header is None:
            header = [fold(c.strip()) for c in cells]
        elif not all(re.fullmatch(r"\s*:?-+:?\s*", c) for c in cells):
            rows.append((number, header, cells[0].strip()))
    rows = [(n, h, c) for n, h, c in rows
            if _lab(c, lab_words) == request.lab and variant(c) == request.variant]
    if any(task_number(c) for _, _, c in rows):
        rows = [(n, h, c) for n, h, c in rows if task_number(c) == request.task]
    return [(n, h) for n, h, _ in rows]


def _lab(cell: str, lab_words: list[str]) -> int | None:
    numbers = {int(cell)} if cell.isdecimal() else lab_numbers(cell, lab_words)
    return numbers.pop() if len(numbers) == 1 else None


def _with_link(line: str, header: list[str], request: LinkRequest) -> str | None:
    cells = _cells(line)
    column = next((i for i, name in enumerate(header) if name in _FILE_COLUMNS), None)
    if request.report and "sprawozdanie" in header:
        reports = header.index("sprawozdanie")
        if reports < len(cells) and not cells[reports].strip():
            column = reports
    if column is None or column >= len(cells):
        return None
    label = "sprawozdanie" if request.report else PurePosixPath(request.path).name
    link = f"[[{request.path}\\|{label}]]"
    old = cells[column]
    new = f"{old.rstrip()}, {link}{old[len(old.rstrip()):]}" if old.strip() else f" {link} "
    # Replace exactly this cell, so that the rest of the line stays byte for byte.
    ends = [m.end() for m in re.finditer(_PIPE, line)]
    start = ends[column]
    return line[:start] + new + line[start + len(old):]


def obsidian_root(vault: Path) -> Path:
    for folder in (vault, *vault.parents):
        if (folder / ".obsidian").is_dir():
            return folder
    return vault


def request_for(path: Path, settings: Settings) -> tuple[Path, Subject, LinkRequest] | None:
    """The index note and link for a new vault file, or None if it is not in a lab folder."""
    for subject in settings.subjects:
        folder = settings.vault / subject.vault
        if not winfs.is_inside(path, folder):
            continue
        inside = path.relative_to(folder).parts
        numbers = lab_numbers(inside[0], subject.lab_words) if len(inside) > 1 else set()
        if len(numbers) != 1:
            return None
        report = re.search(r"(?<![a-z])sprawozdani", fold(path.name)) is not None
        task = task_number(inside[1]) if len(inside) > 2 else None
        link = path.relative_to(obsidian_root(settings.vault)).as_posix()
        return folder / subject.index, subject, LinkRequest(
            link, numbers.pop(), variant(inside[0]), task or task_number(path.name), report)
    return None
