import unicodedata

import pytest

from desktop_cleaner.names import (alias_in, fold, is_meaningless, lab_numbers, pattern, same_name,
                                   task_number, topic_words, variant)


@pytest.mark.parametrize("a, b", [
    ("PO lab5 zad1 v3.docx", "PO_lab5_zad1_v3.docx"),
    ("raport.pdf", "Raport (1).pdf"),
    ("raport.pdf", "raport(2).PDF"),
    ("sprawozdanie_-_watki.docx", "sprawozdanie watki.docx"),
    ("wątki.pdf", unicodedata.normalize("NFD", "wątki.pdf")),
])
def test_same_name(a, b):
    assert same_name(a, b)


@pytest.mark.parametrize("a, b", [
    ("lab1 2.pdf", "lab 12.pdf"),
    ("raport.pdf", "raport.docx"),
    ("watki.pdf", "wątki.pdf"),
    ("main1.cpp", "main2.cpp"),
])
def test_different_names(a, b):
    assert not same_name(a, b)


@pytest.mark.parametrize("name, numbers", [
    ("AOK_Lab6_GROUP_00_sprawozdanie.pdf", {6}),
    ("PO lab5 zad1 v3.docx", {5}),
    ("Lab6.1.pdf", {6}),
    ("LAB2SWB", {2}),
    ("lab2PM.txt", {2}),
    ("Lab 06 - zadania.odt", {6}),
    ("Lab 10 - kolejki", {10}),
    ("laboratorium_nr_7.pdf", {7}),
    ("Lab5 i Lab6.pdf", {5, 6}),
    ("labzsk-pao.html", set()),
    ("kolaboracja 5.pdf", set()),
    ("slab3.pdf", set()),
    ("4564564.pdf", set()),
])
def test_lab_numbers(name, numbers):
    assert lab_numbers(name, ["Lab"]) == numbers


@pytest.mark.parametrize("name, numbers", [
    ("Ćw 41 - Krążek Maxwella", {41}),
    ("cw5_karta_pomiarow.jpg", {5}),
    ("LabFiz_41-XI.2023.pdf", {41}),
    ("ćwiczenie 5.pdf", {5}),
])
def test_physics_lab_numbers(name, numbers):
    assert lab_numbers(name, ["Ćw", "LabFiz"]) == numbers


def test_task_and_variant():
    assert task_number("PO lab5 zad1 v3.docx") == 1
    assert task_number("Info_Zad2.txt") == 2
    assert task_number("Zadanie Lab6.pdf") is None
    assert variant("Lab 2 PD - Parkingi") == variant("lab2pd") == "pd"
    assert variant("Lab 2 - Pojazd") == ""


@pytest.mark.parametrize("name, alias, found", [
    ("AOK_Lab6.pdf", "AOK", True),
    ("aok lab6.pdf", "AOK", True),
    ("LAB2SWB", "SWB", True),
    ("PO lab5 zad1.docx", "PO", True),
    ("po_lab5.zip", "PO", True),
    ("notatki po zajęciach.txt", "PO", False),
    ("Powtórka.pdf", "PO", False),
    ("Bazy danych projekt.pdf", "Bazy danych", True),
])
def test_alias_in_name(name, alias, found):
    assert alias_in(name, alias) is found


def test_pattern_ignores_numbers():
    assert pattern("PO_lab5_zad1_v3.docx") == pattern("PO lab4 zad2 v3.docx")
    assert pattern("PO_lab5.docx") != pattern("AOK_lab5.docx")


def test_fold_and_topic_words():
    assert fold("Wątki ŻÓŁĆ") == "watki zolc"
    assert topic_words("sprawozdanie_-_muteksy.docx") == {"muteksy"}
    assert topic_words("Lab 6 - WinDLX arytmetyka") == {"windlx", "arytmetyka"}


@pytest.mark.parametrize("name, meaningless", [
    ("4564564.pdf", True), ("Lab6.1.pdf", True), ("lab6.pdf", True), ("document (3).pdf", True),
    ("asdasd.docx", False), ("semafory.pdf", False), ("AOK_Lab6_GROUP_00_sprawozdanie.pdf", False),
])
def test_meaningless_names(name, meaningless):
    assert is_meaningless(name) is meaningless


@pytest.mark.parametrize("name", ["lab2PO.txt", "lab2SO.txt"])
def test_short_alias_glued_to_a_number_is_not_a_subject(name):
    assert not alias_in(name, "PO") and not alias_in(name, "SO")
