import pytest

from desktop_cleaner import text as text_module
from desktop_cleaner.hashing import Cache
from desktop_cleaner.text import read_document
from tests.documents import docx, odt, pdf, pptx


@pytest.mark.parametrize("name, data", [
    ("a.pdf", pdf("Lab 6 WinDLX", "druga strona")),
    ("a.docx", docx("Lab 6 WinDLX", "druga strona")),
    ("a.pptx", pptx("Lab 6 WinDLX", "druga strona")),
    ("a.odt", odt("Lab 6 WinDLX", "druga strona")),
    ("a.txt", "Lab 6 WinDLX\r\ndruga strona".encode()),
])
def test_text_is_read(name, data):
    document = read_document(name, data)
    assert document.readable
    assert document.text.split() == ["Lab", "6", "WinDLX", "druga", "strona"]


def test_page_count():
    assert read_document("a.pdf", pdf("a", "b", "c")).pages == 3


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1250"])
def test_polish_characters_in_source_files(encoding):
    assert "wątki żółć" in read_document("a.c", "// wątki żółć".encode(encoding)).text


def test_polish_characters_in_docx():
    assert read_document("a.docx", docx("Sprawozdanie: wątki")).text == "Sprawozdanie: wątki"


def test_pdf_without_text_is_unreadable_but_has_pages():
    document = read_document("a.pdf", pdf("", ""))
    assert not document.readable and document.pages == 2


@pytest.mark.parametrize("name", ["a.pdf", "a.docx", "a.pptx", "a.odt"])
def test_damaged_document_is_unreadable_not_a_crash(name):
    document = read_document(name, b"garbage")
    assert not document.readable and document.text == ""


def test_other_types_have_no_text():
    assert not read_document("a.exe", b"MZ lab 6").readable


def test_same_text_ignores_whitespace_only():
    a = read_document("a.pdf", pdf("Zadanie   Lab6\nWinDLX", note="1"))
    b = read_document("b.pdf", pdf("Zadanie Lab6 WinDLX", note="2"))
    c = read_document("c.pdf", pdf("Zadanie Lab7 WinDLX"))
    assert a.text_key == b.text_key != c.text_key


def test_documents_are_cached_by_content(tmp_path, monkeypatch):
    for name in ("a.pdf", "b.pdf"):
        (tmp_path / name).write_bytes(pdf("Lab 6"))
    with Cache(tmp_path / "cache.db") as cache:
        first = cache.document(tmp_path / "a.pdf")
        monkeypatch.setattr(text_module, "read_document", None)
        assert cache.document(tmp_path / "b.pdf") == first
