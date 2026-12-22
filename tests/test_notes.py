import pytest

from desktop_cleaner.notes import LinkRequest, add_links
from tests.cleaning import clean, data_folder, plan_for
from tests.documents import docx, pdf

NOTE = """# SO
| Lab | Temat | Pliki |
|---|---|---|
| 7 | Sygnały | |
| 8 | Muteksy | [[SO/Lab 8/m.pdf\\|m]] |
| 9 | Semafory | [[SO/Lab 9/semafory.pdf\\|semafory]] |
"""


def link(lab=8, file="SO/Lab 8/raport.docx", **rest):
    return LinkRequest(path=file, lab=lab, **rest)


def add(text, *requests, words=("Lab",)):
    return add_links(text, list(requests), list(words))


def changed(before, after):
    return [(a, b) for a, b in zip(before.split("\n"), after.split("\n")) if a != b]


def test_link_is_added_to_the_row_of_the_lab():
    after, missing = add(NOTE, link())
    assert missing == []
    assert changed(NOTE, after) == [(
        "| 8 | Muteksy | [[SO/Lab 8/m.pdf\\|m]] |",
        "| 8 | Muteksy | [[SO/Lab 8/m.pdf\\|m]], [[SO/Lab 8/raport.docx\\|raport.docx]] |")]


def test_empty_cell():
    after, _ = add(NOTE, link(lab=7))
    assert "| 7 | Sygnały | [[SO/Lab 8/raport.docx\\|raport.docx]] |" in after


def test_line_endings_and_everything_else_stay():
    note = NOTE.replace("\n", "\r\n") + "bez końca linii"
    after, _ = add(note, link())
    assert after.count("\r\n") == note.count("\r\n") and after.endswith("bez końca linii")
    assert after.replace(", [[SO/Lab 8/raport.docx\\|raport.docx]]", "") == note


def test_report_goes_to_an_empty_report_column():
    note = ("| Lab | Temat | Sprawozdanie | Pliki |\n|---|---|---|---|\n"
            "| 5 | A | [[x.pdf\\|PDF]] | |\n| 6 | B | | [[y.s\\|y.s]] |\n")
    after, _ = add(note, link(lab=6, report=True))
    assert "| 6 | B | [[SO/Lab 8/raport.docx\\|sprawozdanie]] | [[y.s\\|y.s]] |" in after
    after, _ = add(note, link(lab=5, report=True))
    assert "| 5 | A | [[x.pdf\\|PDF]] | [[SO/Lab 8/raport.docx\\|sprawozdanie]] |" in after


def test_several_links_to_one_note():
    after, missing = add(NOTE, link(), link(file="SO/Lab 8/kod.c"), link(lab=9, file="SO/Lab 9/k.c"))
    assert missing == []
    assert "raport.docx]], [[SO/Lab 8/kod.c\\|kod.c]] |" in after and "[[SO/Lab 9/k.c\\|k.c]]" in after


@pytest.mark.parametrize("note", [
    "bez tabeli", NOTE.replace("| 8 |", "| 10 |"), NOTE + "| 8 | drugi raz | |\n",
    "| Lab | Temat |\n|---|---|\n| 8 | Muteksy |\n",
])
def test_no_row_two_rows_or_no_column_leave_the_note_alone(note):
    after, missing = add(note, link())
    assert after == note
    assert [m.path for m in missing] == ["SO/Lab 8/raport.docx"]


@pytest.mark.parametrize("present", [
    "[[SO/Lab 8/raport.docx\\|x]]", "[[SO/Lab 8/raport.docx]]", "![[so/lab 8/RAPORT.docx]]"])
def test_existing_link_is_not_repeated(present):
    note = NOTE.replace("[[SO/Lab 8/m.pdf\\|m]]", present)
    assert add(note, link()) == (note, [])


def test_task_picks_one_of_several_rows():
    note = ("| Zadanie | Pliki |\n|---|---|\n| Lab 5 zad 1 | a |\n| Lab 5 zad 2 | b |\n"
            "| Lab 2 | c |\n| Lab 2 PD | d |\n")
    after, missing = add(note, link(lab=5, task=2))
    assert changed(note, after)[0][0] == "| Lab 5 zad 2 | b |" and not missing
    assert add(note, link(lab=5))[1]
    after, _ = add(note, link(lab=2, variant="pd"))
    assert changed(note, after)[0][0] == "| Lab 2 PD | d |"
    after, _ = add(note, link(lab=2))
    assert changed(note, after)[0][0] == "| Lab 2 | c |"


@pytest.mark.parametrize("name", ["a#b.pdf", "a^b.pdf", "a[1].pdf"])
def test_name_that_obsidian_cannot_link(name):
    after, missing = add(NOTE, link(file=f"SO/Lab 8/{name}"))
    assert after == NOTE and missing


# In a real cleanup

@pytest.fixture
def world(world):
    return world.with_archive()


def test_cleanup_links_the_new_file_and_keeps_a_backup_of_the_note(world):
    note = world.vault / "SO/SO.md"
    before = note.read_bytes()
    world.put(world.desktop, {"sprawozdanie_muteksy.docx": docx("Sprawozdanie: muteksy")})
    summary = clean(world)
    text = note.read_bytes().decode("utf-8")
    assert "[[SO/Lab 8 - muteksy/sprawozdanie_muteksy.docx\\|sprawozdanie]]" in text
    assert text.count("\r\n") == before.count(b"\r\n") == text.count("\n")
    assert before in [p.read_bytes() for p in data_folder(world).rglob("SO.md")]
    assert summary.missing_links == [] and summary.linked == [note]


def test_missing_links_are_listed(world):
    world.put(world.desktop, {"SO_Lab10_kolejki.pdf": pdf("Kolejki"), "PO lab5 opis.docx": docx("x")})
    summary = clean(world)
    assert {p.name for p in summary.missing_links} == {"SO_Lab10_kolejki.pdf", "PO lab5 opis.docx"}
    assert summary.linked == []


def test_materials_need_no_link(world):
    world.put(world.desktop, {"Etapy potoku.pdf": pdf(
        "Etapy potoku DLX\nIF ID EX MEM WB\nZaleznosci danych w WinDLX")})
    summary = clean(world)
    assert summary.missing_links == [] and summary.linked == []


def test_links_start_at_the_obsidian_folder(world):
    (world.vault.parent / ".obsidian").mkdir()
    world.put(world.desktop, {"SO_Lab8.txt": "nowe notatki"})
    clean(world)
    assert "[[UNI/SO/Lab 8 - muteksy/SO_Lab8.txt" in (world.vault / "SO/SO.md").read_text("utf-8")


def test_note_that_is_not_utf8_is_left_alone(world):
    note = world.vault / "SO/SO.md"
    note.write_bytes("| Lab | Pliki |\n|---|---|\n| 8 | wątki |\n".encode("cp1250"))
    before = note.read_bytes()
    world.put(world.desktop, {"SO_Lab8.txt": "nowe notatki"})
    assert clean(world).missing_links
    assert note.read_bytes() == before


def test_replaced_file_is_already_linked(world):
    note = world.vault / "SO/SO.md"
    world.put(world.vault, {"SO/SO.md": note.read_text("utf-8").replace(
        "|pierwsze.c]]", "|pierwsze.c]], [[SO/Lab 6 - wątki/sprawozdanie_watki.docx\\|s]]")})
    before = note.read_bytes()
    world.put(world.desktop, {"sprawozdanie_watki.docx": docx("Sprawozdanie: wątki", "Nowe")})
    summary = clean(world, {"sprawozdanie_watki.docx": "Replace"}, plan=plan_for(world))
    assert note.read_bytes() == before and summary.missing_links == []
