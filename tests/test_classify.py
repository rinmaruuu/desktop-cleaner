import pytest

from desktop_cleaner.classify import Classifier
from desktop_cleaner.hashing import Cache
from desktop_cleaner.index import CopyIndex
from desktop_cleaner.text import read_document
from desktop_cleaner.vaultmap import VaultMap
from tests.documents import docx, pdf
from tests.world import DESKTOP


@pytest.fixture
def guess(world, tmp_path):
    world.with_archive()
    with Cache(tmp_path / "cache.db") as cache:
        vault = VaultMap.build(world.settings)
        index = CopyIndex.build({"vault": world.vault, "uni": world.uni}, cache)
        classifier = Classifier(vault, index, cache)

        def guess(name, data=b""):
            data = data.encode() if isinstance(data, str) else data
            return classifier.guess(name, read_document(name, data))

        yield guess


@pytest.mark.parametrize("name, subject, lab, purpose", [
    ("AOK_Lab6_GROUP_00_sprawozdanie.pdf", "AOK", 6, "report"),
    ("Etapy potoku.pdf", "AOK", None, "material"),
    ("Lab6.1.pdf", "AOK", 6, "task"),
    ("4564564.pdf", "AOK", 6, "task"),
    ("sprawozdanie_muteksy.docx", "SO", 8, "report"),
    ("sprawozdanie_watki.docx", "SO", 6, "report"),
])
def test_main_test_case(guess, name, subject, lab, purpose):
    result = guess(name, DESKTOP[name])
    assert (result.subject, result.lab, result.purpose) == (subject, lab, purpose)
    assert result.clear
    assert result.reason


def test_name_with_subject_and_lab_is_enough(guess):
    result = guess("PO lab5 zad2 zrzut.png")
    assert (result.subject, result.lab, result.task, result.clear) == ("PO", 5, 2, True)


def test_physics_spelling(guess):
    result = guess("LabFiz_41-XI.2023.pdf", pdf("Krazek Maxwella energia"))
    assert (result.subject, result.lab, result.clear) == ("Fizyka 2", 41, True)


def test_similar_file_in_the_vault_decides_the_purpose(guess):
    result = guess("PO lab6 zad1 v3.docx", docx("Zadanie 1: Biblioteka"))
    assert (result.subject, result.lab, result.purpose) == ("PO", 6, "material")
    assert "similar" in result.reason


def test_source_code_is_recognized_by_its_text(guess):
    result = guess("prog.c", "#include <REGX52.H>\nvoid timer0() interrupt 1 { P1 = 0; }\n")
    assert result.subject == "SWB" and result.purpose == "code"


def test_name_and_topic_that_disagree_are_a_conflict(guess):
    result = guess("AOK_Lab6_muteksy.pdf", pdf("Muteksy pthread mutex lock unlock trylock"))
    assert not result.clear
    assert "SO" in result.reason and "AOK" in result.reason


def test_two_labs_in_the_name_are_a_conflict(guess):
    assert not guess("AOK Lab5 Lab6.pdf", pdf("WinDLX")).clear


def test_two_subjects_in_the_name_are_a_conflict(guess):
    result = guess("AOK_SO_Lab6.pdf", pdf("Lab"))
    assert not result.clear


def test_topic_that_fits_two_labs_leaves_the_lab_open(guess):
    result = guess("WinDLX.pdf", pdf("Sprawozdanie WinDLX"))
    assert result.subject == "AOK" and result.lab is None and not result.clear


def test_lab_without_subject_or_text_is_unclear_but_university(guess):
    result = guess("lab6.pdf", pdf(""))
    assert result.subject is None and result.lab == 6
    assert not result.clear and result.university


@pytest.mark.parametrize("name, data", [
    ("umowa najmu.pdf", pdf("Umowa najmu lokalu mieszkalnego\nWynajmujacy oraz najemca\nCzynsz")),
    ("IMG_2041.jpg", b"\xff\xd8photo"),
    ("lista.txt", "mleko\nchleb\njajka\n"),
])
def test_personal_files_are_not_university_files(guess, name, data):
    result = guess(name, data)
    assert result.subject is None and not result.university


def test_new_lab_number_is_clear(guess):
    result = guess("SO_Lab10_kolejki.pdf", pdf("Kolejki komunikatow"))
    assert (result.subject, result.lab, result.clear) == ("SO", 10, True)


def test_lab_known_only_from_similar_text_is_a_question(guess):
    # Code for a new lab also looks like the code of the previous one.
    result = guess("prog.c", "#include <REGX52.H>\nvoid timer0() interrupt 1 { P1 = 0; }\n")
    assert result.lab == 3 and not result.clear


def test_class_name_in_a_source_file_is_not_a_lab_topic(guess):
    assert not guess("Sklep.cpp", "class Sklep {};").clear


def test_subject_in_the_name_and_a_different_text_are_a_conflict(guess):
    text = "RAPS RAE LR RR mikroprogram skoki potokowego procesora DLX WinDLX rejestry wektor"
    assert not guess("PO lab5.txt", text).clear


def test_teaching_material_needs_a_lab_when_the_subject_has_no_materials_folder(guess):
    result = guess("prezentacja.pdf", pdf("pthread mutex trylock muteks pthread_mutex_unlock"))
    assert result.subject == "SO" and result.purpose == "material" and not result.clear


def test_topic_finds_the_homework_variant(world, tmp_path):
    world.with_archive()
    (world.vault / "PO" / "Lab 2 PD - Garaze").mkdir()
    with Cache(tmp_path / "cache.db") as cache:
        classifier = Classifier(VaultMap.build(world.settings), CopyIndex(), cache)
        result = classifier.guess("sprawozdanie_garaze.docx")
    assert (result.subject, result.lab, result.variant) == ("PO", 2, "pd")


@pytest.mark.parametrize("name, data, purpose", [
    # A task sheet may mention the report that has to be written.
    ("1.pdf", pdf("Lab6 2026\nW tym zadaniu k to cyfra numeru autora sprawozdania."), "task"),
    ("1.pdf", pdf("Akademia\nWydzial\nSprawozdanie z laboratorium nr 6\nZadanie 1"), "report"),
    ("1.pdf", pdf("Architektura komputerow\nLaboratorium 4\nWykonawca: Student\nZadanie"), "report"),
    ("1.docx", docx("SYSTEMY OPERACYJNE", "Sprawozdanie z laboratorium numer 8"), "report"),
    ("Antysprawozdanie.pdf", pdf("Wybor ciekawszych elementow ze sprawozdan"), "material"),
    # A long PDF with exercises inside is teaching material, not a task sheet.
    ("1.pdf", pdf("Wprowadzenie, zadanie 1", "b", "c", "d", "e"), "material"),
])
def test_purpose_from_the_text(guess, name, data, purpose):
    assert guess(name, data).purpose == purpose
