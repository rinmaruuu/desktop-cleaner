"""Works out the subject, lab and purpose of a file from its name, its text and similar files."""

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path, PurePath

from desktop_cleaner import winfs
from desktop_cleaner.hashing import Cache
from desktop_cleaner.index import Copy, CopyIndex
from desktop_cleaner.names import (alias_in, fold, is_meaningless, lab_numbers, pattern,
                                   task_number, topic_words, variant)
from desktop_cleaner.text import PLAIN_SUFFIXES, SUFFIXES, Document
from desktop_cleaner.vaultmap import VaultMap

IMAGES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".heic"})
CODE = PLAIN_SUFFIXES - {".txt", ".md", ".log", ".csv"}
_MAX_LEARNED = 20 * 2**20
_READ_CHARS = 20_000
_TASK_PAGES = 4         # longer PDFs with exercises are teaching material

# Below MIN_SCORE a text shares only everyday words with a subject. MARGIN is how many times
# better than the runner-up the winner must be. Tuned by hiding vault files one at a time.
MIN_SCORE = 0.5
MIN_SHARED = 3
MARGIN = 1.6

_STOPWORDS = frozenset("""
    the and for with that this from are was not you can int void char return include main std using
    namespace string const class public private endl cout nad pod przez oraz lub dla jest nie jak
    tak ale czy ktory ktora ktore tego tym ten jako przy bez wszystkie wszystkich nalezy moze
    zostal zostala byc sie jego tylko kazdy kazda dwa trzy jeden
""".split())


@dataclass
class Guess:
    subject: str | None = None
    lab: int | None = None
    variant: str = ""
    task: int | None = None
    purpose: str = "document"       # report, task, material, code, image or document
    clear: bool = False
    university: bool = False
    reason: str = ""


class Classifier:
    def __init__(self, vault: VaultMap, index: CopyIndex, cache: Cache):
        self._vault, self._cache = vault, cache
        self._words = {name: Counter() for name in vault}
        self._lab_words = {name: defaultdict(Counter) for name in vault}
        self._patterns = defaultdict(Counter)
        for copy in index.files:
            self._learn(copy)
        for name, entry in vault.items():
            for row in entry.rows:
                self._count(name, entry.row_number(row), _text_words(" ".join(row.cells)), 1)

    # Learning from the files that already have a place

    def _learn(self, copy: Copy, weight: int = 1):
        name, lab, in_materials = self._place(copy.path)
        if name is None:
            return
        found = topic_words(copy.path.name)
        if copy.path.suffix.lower() in SUFFIXES and copy.size <= _MAX_LEARNED:
            found |= _text_words(self._cache.document(copy.path).text)
        self._count(name, lab, found, weight)
        if copy.place == "vault" and self._has_pattern(copy.path.name):
            self._patterns[pattern(copy.path.name)][name, in_materials] += weight

    def _has_pattern(self, name: str) -> bool:
        """`lab6.pdf` or `main1.cpp` looks similar to files of any subject, so it proves nothing."""
        return not is_meaningless(name) or bool(self._named(name))

    def _named(self, name: str) -> list[str]:
        return [s for s, entry in self._vault.items()
                if any(alias_in(name, a) for a in {s, entry.subject.uni, *entry.subject.aliases})]

    def _count(self, name: str, lab: int | None, found: set[str], weight: int):
        for word in found:
            self._words[name][word] += weight
            if lab is not None:
                self._lab_words[name][lab][word] += weight

    def _place(self, path: Path) -> tuple[str | None, int | None, bool]:
        for name, entry in self._vault.items():
            for root, labs in ((entry.folder, entry.labs), (entry.uni_folder, entry.uni_labs)):
                if winfs.is_inside(path, root):
                    lab = next((x.number for x in labs if winfs.is_inside(path, x.folder)), None)
                    materials = entry.materials and winfs.is_inside(path, entry.materials)
                    return name, lab, bool(materials)
        return None, None, False

    # Guessing

    def guess(self, name: str, document: Document = Document()) -> Guess:
        result = Guess(task=task_number(name), variant=variant(name))
        reasons, conflicts = [], []
        found = _text_words(document.text)

        named = self._named(name)
        # A lab word that only one subject uses, such as "Ćw", names the subject as well.
        if not named:
            named = self._by_own_lab_word(name)
        topics = self._topics(name)
        similar = self._patterns.get(pattern(name)) if self._has_pattern(name) else None
        similar = Counter(similar or {})
        by_text = self._closest(found, self._words)

        topic_subjects = {s for s, _, _ in topics}
        similar_subjects = {s for (s, _), n in similar.items() if n > 0}
        if len(named) > 1:
            conflicts.append(f"the name mentions {' and '.join(named)}")
        elif named:
            result.subject = named[0]
            reasons.append(f"the name says {named[0]}")
            others = topic_subjects - {named[0]}
            if others and named[0] not in topic_subjects:
                conflicts.append(f"the name says {named[0]}, but its topic belongs to "
                                 f"{' and '.join(sorted(others))}")
            elif by_text and by_text[0] != named[0]:
                conflicts.append(f"the name says {named[0]}, but the text is closer to {by_text[0]}")
        elif len(topic_subjects | similar_subjects) == 1:
            result.subject = (topic_subjects | similar_subjects).pop()
            if by_text and by_text[0] != result.subject:
                conflicts.append(f"the name fits {result.subject}, but the text is closer to "
                                 f"{by_text[0]}")
        elif by_text:
            result.subject = by_text[0]
            reasons.append(f"the text is closest to {by_text[0]} ({', '.join(by_text[1])})")
        elif topic_subjects | similar_subjects:
            conflicts.append("the name fits " + " and ".join(
                sorted(topic_subjects | similar_subjects)))

        self._find_lab(result, name, document, topics, found, reasons, conflicts)
        result.purpose = _purpose(name, document)
        if result.subject and result.purpose in ("document", "task", "material"):
            places = {m for (s, m), n in similar.items() if s == result.subject and n > 0}
            if len(places) == 1:
                in_materials = places.pop()
                if in_materials:
                    result.purpose = "material"
                elif result.purpose == "material":
                    result.purpose = "document"
                reasons.append("similar files are in the vault")

        result.university = bool(result.subject or result.lab is not None or conflicts)
        has_labs = bool(result.subject and self._vault[result.subject].labs)
        result.clear = bool(result.subject and not conflicts and (
            result.lab is not None or not has_labs
            or self._goes_to_materials(result.subject, result.purpose)))
        if not conflicts and result.subject and not result.clear:
            conflicts.append("the lab is not clear")
        if result.subject is None and not conflicts:
            conflicts.append("nothing says which subject it belongs to" if result.university
                             else "nothing links it to a subject")
        text = "; ".join(conflicts or reasons)
        result.reason = text[:1].upper() + text[1:]
        return result

    def _by_own_lab_word(self, name: str) -> list[str]:
        common = Counter(fold(w) for e in self._vault.values() for w in e.subject.lab_words)
        return [s for s, entry in self._vault.items()
                if lab_numbers(name, [w for w in entry.subject.lab_words if common[fold(w)] == 1])]

    def _topics(self, name: str) -> set[tuple[str, int, str]]:
        """Labs whose folder name shares a topic word with the file name."""
        own = {w for w in topic_words(name) if len(w) >= 4}
        if PurePath(name).suffix.lower() in CODE:
            return set()        # class names repeat from lab to lab
        return {(s, lab.number, lab.variant) for s, entry in self._vault.items() for lab in entry.labs
                if any(_same_topic(a, b) for a in own for b in topic_words(lab.folder.name))}

    def _find_lab(self, result, name, document, topics, found, reasons, conflicts):
        subject = result.subject
        lab_words = self._vault[subject].subject.lab_words if subject else ["Lab"]
        in_name = lab_numbers(name, lab_words)
        if len(in_name) > 1:
            conflicts.append("the name mentions labs " + " and ".join(map(str, sorted(in_name))))
        elif in_name:
            result.lab = in_name.pop()
            reasons.append(f"the name says lab {result.lab}")
        elif subject:
            by_topic = {(n, v) for s, n, v in topics if s == subject}
            in_text = lab_numbers(document.text[:300], lab_words)
            if len(by_topic) == 1:
                result.lab, result.variant = by_topic.pop()
                reasons.append(f"its topic is lab {result.lab} of {subject}")
            elif len(in_text) == 1:
                result.lab = in_text.pop()
                reasons.append(f"the text starts with lab {result.lab}")
            elif not self._goes_to_materials(subject, _purpose(name, document)):
                # Only a suggestion: a new lab also looks like the one before it.
                closest = self._closest(found, self._lab_words[subject])
                if closest:
                    result.lab = closest[0]
                    conflicts.append(f"only its text suggests lab {closest[0]} of {subject}")

    def _goes_to_materials(self, subject: str, purpose: str) -> bool:
        return purpose == "material" and self._vault[subject].materials is not None

    def _closest(self, found: set[str], groups: dict) -> tuple[object, list[str]] | None:
        """The one group whose vocabulary clearly fits best, with the words that decided."""
        if not found or not groups:
            return None
        spread = Counter(w for words in groups.values() for w in found if words[w] > 0)
        scores = {}
        for key, words in groups.items():
            if sum(words[w] > 0 for w in found) < MIN_SHARED:
                continue
            size = sum(1 for n in words.values() if n > 0)
            if size:
                shared = sum(math.log((len(groups) + 1) / spread[w]) for w in found if words[w] > 0)
                scores[key] = shared / math.sqrt(size + 50) / math.sqrt(len(found) + 10) * 10
        ranked = sorted(scores.items(), key=lambda x: -x[1])
        if not ranked or ranked[0][1] < MIN_SCORE:
            return None
        if len(ranked) > 1 and ranked[0][1] < MARGIN * ranked[1][1]:
            return None
        winner = ranked[0][0]
        deciding = sorted((w for w in found if groups[winner][w] > 0),
                          key=lambda w: (spread[w], -groups[winner][w], w))
        return winner, deciding[:3]


def _same_topic(a: str, b: str) -> bool:
    """Equal, or different endings of one Polish word: `semafor` and `semafory`."""
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    return len(short) >= 5 and len(long) - len(short) <= 3 and long[:len(short) - 1] == short[:-1]


def _text_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[^\W\d_]{3,}", fold(text[:_READ_CHARS])) if w not in _STOPWORDS}


def _purpose(name: str, document: Document) -> str:
    suffix = PurePath(name).suffix.lower()
    folded, start = fold(name), fold(document.text[:500])
    if re.search(r"(?<![a-z])(sprawozdani|raport|report)", folded):
        return "report"
    if suffix in IMAGES:
        return "image"
    if suffix in CODE:
        return "code"
    if re.search(r"(?<![a-z])(zad|zadani[ea]|polecenie)(?![a-z])", folded):
        return "task"
    # Task sheets mention reports too, so only a title or an author field makes a report.
    if re.search(r"(?m)^\W*sprawozdanie(?![a-z])|wykonawca\s*:", start):
        return "report"
    if (document.pages or 1) <= _TASK_PAGES and re.search(r"(?<![a-z])(zadani[eau]|poleceni)", start):
        return "task"
    return "material" if suffix in (".pdf", ".pptx", ".ppt", ".odp") else "document"
