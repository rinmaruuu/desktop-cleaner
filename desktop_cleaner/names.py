"""What can be read from a file or folder name."""

import re
import unicodedata
from pathlib import PurePath

_KIND_WORDS = {
    "sprawozdanie", "sprawozdania", "raport", "report", "zadanie", "zadania", "zad", "polecenie",
    "lab", "laboratorium", "labfiz", "cw", "cwiczenie", "info", "nr", "wersja",
    "final", "kopia", "copy", "new", "nowy", "main", "ekran", "zrzut", "zrzuty", "ekranu",
    "screenshot", "diagram", "program", "skrypt", "log", "document", "dokument", "untitled",
    "bez", "nazwy", "scan", "skan", "download", "image", "img", "file", "plik",
    "kod", "code",
}
_GENERIC = _KIND_WORDS - {"sprawozdanie", "sprawozdania", "raport", "report"}


def nfc(name: str) -> str:
    return unicodedata.normalize("NFC", name)


def fold(text: str) -> str:
    """Lower case without Polish diacritics: file names often drop them."""
    text = text.replace("ł", "l").replace("Ł", "L")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def same_name(a: str, b: str) -> bool:
    return _name_key(a) == _name_key(b)


def _name_key(name: str) -> tuple[str, str]:
    path = PurePath(nfc(name))
    stem = re.sub(r"\s*\(\d+\)$", "", path.stem)
    return re.sub(r"[\s_-]+", " ", stem).strip().casefold(), path.suffix.casefold()


def pattern(name: str) -> tuple[str, str]:
    """Equal for names that differ only in numbers, such as two labs' task sheets."""
    stem, suffix = _name_key(name)
    return re.sub(r"\d+", "#", stem), suffix


def words(name: str) -> list[str]:
    """Letter runs, keeping case: `LAB2SWB_v3` gives LAB, SWB, v."""
    return re.findall(r"[^\W\d_]+", nfc(name))


def lab_numbers(name: str, lab_words: list[str]) -> set[int]:
    text = fold(name)
    numbers = set()
    for word in lab_words:
        word = fold(word)
        long_form = {"lab": "lab(?:oratorium|\\.)?", "cw": "cw(?:iczenie|iczenia|\\.)?"}.get(
            word, re.escape(word))
        found = re.findall(rf"(?<![a-z]){long_form}[\s_-]*(?:nr[\s_.-]*)?(\d{{1,2}})(?!\d)", text)
        numbers |= {int(n) for n in found}
    return numbers


def task_number(name: str) -> int | None:
    found = {int(n) for n in re.findall(r"(?<![a-z])zad(?:anie)?[\s_.-]*(\d{1,2})(?!\d)", fold(name))}
    return found.pop() if len(found) == 1 else None


def variant(name: str) -> str:
    """`pd` (homework) labs live beside the lab with the same number."""
    return "pd" if "pd" in [w.casefold() for w in words(name)] else ""


def alias_in(name: str, alias: str) -> bool:
    if len(alias) > 2:
        return re.search(rf"(?<![a-z]){re.escape(fold(alias))}(?![a-z])", fold(name)) is not None
    # Two-letter subjects are also ordinary Polish words ("po"), so case or a lab must confirm them.
    if re.search(rf"(?<![^\W_]){re.escape(alias)}(?![^\W_])", nfc(name)):
        return True
    short = re.escape(fold(alias))
    return re.search(rf"(?<![a-z0-9]){short}[\s_-]*lab|lab[\s_-]*\d+[\s_-]+{short}(?![a-z0-9])",
                     fold(name)) is not None


def topic_words(name: str) -> set[str]:
    path = PurePath(name)
    stem = path.stem if re.fullmatch(r"\.[A-Za-z]\w{0,5}", path.suffix) else name
    return {fold(w) for w in words(stem)
            if len(w) >= 3 and fold(w) not in _KIND_WORDS}


def is_meaningless(name: str) -> bool:
    """Nothing in the name says what the file is: only numbers and words like `lab`."""
    stem = PurePath(name).stem
    return all(len(w) < 3 or fold(w) in _GENERIC for w in words(stem))
