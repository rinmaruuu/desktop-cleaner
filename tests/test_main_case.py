"""The main test case from SPEC.md, section 10: the plan."""

import subprocess
import sys

import pytest

from desktop_cleaner.hashing import Cache
from desktop_cleaner.plan import PlacesError, make_plan


@pytest.fixture
def full(world):
    return world.with_archive().with_desktop()


@pytest.fixture
def plan(full, tmp_path):
    with Cache(tmp_path / "data" / "cache.db") as cache:
        return make_plan(full.settings, cache)


@pytest.fixture
def find(plan):
    return lambda name: next(p for p in plan.proposals if name in [i.name for i in p.items])


def target(proposal):
    return proposal.options[proposal.recommended].targets[0]


@pytest.mark.parametrize("name, vault, uni", [
    ("AOK_Lab6_GROUP_00_sprawozdanie.pdf", "AOK/Lab 6 - WinDLX arytmetyka", "AOK/LAB6"),
    ("Etapy potoku.pdf", "AOK/Materiały", "AOK/LAB6"),
    ("sprawozdanie_muteksy.docx", "SO/Lab 8 - muteksy", "SO/Lab8"),
])
def test_new_files_go_to_the_vault_and_uni(find, full, name, vault, uni):
    proposal = find(name)
    assert not proposal.question
    assert target(proposal).vault == full.vault / vault / name
    assert target(proposal).uni == full.uni / uni / name


def test_three_printouts(find, full):
    proposal = find("lab6.pdf")
    assert proposal.question and len(proposal.items) == 3
    option = proposal.options[proposal.recommended]
    kept, = [t for t in option.targets if not t.leftover]
    assert kept.vault == full.vault / "AOK/Lab 6 - WinDLX arytmetyka/Zadanie Lab6.pdf"
    assert kept.uni == full.uni / "AOK/LAB6/Zadanie Lab6.pdf"


def test_newer_report(find):
    proposal = find("sprawozdanie_watki.docx")
    assert proposal.question
    assert proposal.options[proposal.recommended].label == "Replace"
    assert target(proposal).replaces.name == "sprawozdanie_watki.docx"


@pytest.mark.parametrize("name, situation", [
    ("semafory.pdf", "S1"), ("PO lab5 zad1 v3.docx", "S1"), ("main1.cpp", "S1"),
    ("main1.exe", "S3"), ("ExampleBrowserSetup-1.0.exe", "S3"),
])
def test_leftovers(find, name, situation):
    proposal = find(name)
    assert (proposal.situation, proposal.question, proposal.group) == (situation, False, "Leftovers")


def test_semaphores_can_go_to_uni_instead(find, full):
    assert find("semafory.pdf").options[1].targets[0].uni == full.uni / "SO/Lab9/semafory.pdf"


@pytest.mark.parametrize("name", ["PO_lab5.zip", "Zad1"])
def test_only_copies(find, name):
    proposal = find(name)
    assert proposal.question and proposal.label == "Only copy"
    assert len(proposal.only_copies) == 2


def test_protected_entries_are_not_in_the_plan(plan):
    names = [i.name for p in plan.proposals for i in p.items] + [s.path.name for s in plan.skipped]
    assert len(names) == 14
    assert not {"UNI", "desktop.ini", "Example.lnk"} & set(names)


def test_missing_vault_stops_the_plan(full, tmp_path):
    full.settings.vault = tmp_path / "gone"
    with Cache(tmp_path / "cache.db") as cache, pytest.raises(PlacesError, match="gone"):
        make_plan(full.settings, cache)


def run(*arguments):
    return subprocess.run([sys.executable, "-m", "desktop_cleaner", *map(str, arguments)],
                          capture_output=True, encoding="utf-8")


def test_command_prints_the_plan_and_changes_nothing(full, tmp_path):
    full.settings.save(tmp_path / "settings.json")
    before = full.snapshot()
    result = run("plan", "--settings", tmp_path / "settings.json", "--data", tmp_path / "data")
    assert result.returncode == 0, result.stderr
    assert full.snapshot() == before
    for text in ("QUESTIONS (4)", "Only copy", "Zadanie Lab6.pdf", "Vault + UNI", "Leftovers",
                 "Lab 6 - WinDLX arytmetyka", "Nothing was changed"):
        assert text in result.stdout


def test_command_explains_a_missing_place(full, tmp_path):
    full.settings.vault = tmp_path / "gone"
    full.settings.save(tmp_path / "settings.json")
    result = run("plan", "--settings", tmp_path / "settings.json", "--data", tmp_path / "data")
    assert result.returncode == 1
    assert "gone" in result.stderr and "Traceback" not in result.stderr


def test_command_explains_missing_settings(tmp_path):
    result = run("plan", "--settings", tmp_path / "none.json", "--data", tmp_path / "data")
    assert result.returncode == 1
    assert "none.json" in result.stderr and "Traceback" not in result.stderr
