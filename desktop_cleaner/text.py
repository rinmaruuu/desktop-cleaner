"""Text of documents, for recognizing the subject and copies of the same document."""

import hashlib
import io
import logging
import os
import re
import zipfile
from dataclasses import dataclass
from xml.etree import ElementTree

import pypdf

from desktop_cleaner.names import nfc

VERSION = 1             # raise when the extraction changes, to drop cached results
MAX_SIZE = 50 * 2**20
_OFFICE_PARTS = {
    ".docx": r"word/document\.xml",
    ".pptx": r"ppt/slides/slide(\d+)\.xml",
    ".odt": r"content\.xml",
    ".odp": r"content\.xml",
}
PLAIN_SUFFIXES = frozenset("""
    .txt .md .log .csv .c .cc .cpp .cxx .h .hpp .java .py .js .ts .css .html .htm .xml .json .sql
    .s .asm .a51 .pm .ps1 .ini .yml .yaml .tex .sh
""".split())
SUFFIXES = PLAIN_SUFFIXES | set(_OFFICE_PARTS) | {".pdf"}

logging.getLogger("pypdf").setLevel(logging.CRITICAL)


@dataclass(frozen=True)
class Document:
    readable: bool = False
    pages: int | None = None
    text: str = ""

    @property
    def text_key(self) -> str | None:
        """Equal for the same text regardless of whitespace."""
        if not self.readable:
            return None
        return hashlib.sha256(re.sub(r"\s+", "", self.text).encode()).hexdigest()


def read_document(name: str, data: bytes) -> Document:
    suffix = os.path.splitext(name)[1].lower()
    if suffix not in SUFFIXES or len(data) > MAX_SIZE:
        return Document()
    try:
        if suffix == ".pdf":
            pages = pypdf.PdfReader(io.BytesIO(data)).pages
            count, text = len(pages), "\n".join(page.extract_text() for page in pages)
        elif suffix in _OFFICE_PARTS:
            count, text = None, _office_text(data, _OFFICE_PARTS[suffix])
        else:
            count, text = None, _decode(data)
    except Exception:       # damaged documents raise almost anything, and none of it is fatal
        return Document(pages=_page_count(data) if suffix == ".pdf" else None)
    text = nfc(text).strip()
    return Document(bool(text), count, text)


def _page_count(data: bytes) -> int | None:
    try:
        return len(pypdf.PdfReader(io.BytesIO(data)).pages)
    except Exception:
        return None


def _office_text(data: bytes, part: str) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        parts = [m for m in map(re.compile(part).fullmatch, archive.namelist()) if m]
        parts.sort(key=lambda m: int(m.group(1)) if m.groups() else 0)
        roots = [ElementTree.fromstring(archive.read(m.string)) for m in parts]
    lines = []
    for root in roots:
        for element in root.iter():
            if element.tag.endswith(("}p", "}h")):
                lines.append("".join(element.itertext()))
    return "\n".join(lines)


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1250", "replace")
