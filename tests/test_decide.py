"""One section per row of the table in SPEC.md, section 5.1."""

import pytest

from desktop_cleaner import decide
from desktop_cleaner.hashing import Cache
from desktop_cleaner.plan import make_plan
from tests.documents import archive, docx, pdf
from tests.world import CODE, PO_TASK, SEMAPHORES, TASK_SHEET


@pytest.fixture
def plan(world, tmp_path):
    world.with_archive()

    def plan(files=None):
        world.put(world.desktop, files or {})
        with Cache(tmp_path / "data" / "cache.db") as cache:
            return make_plan(world.settings, cache)

    return plan


@pytest.fixture
def one(plan):
    def one(files):
        proposal, = plan(files).proposals
        return proposal
    return one


def labels(proposal):
    return [option.label for option in proposal.options]


def recommended(proposal):
    return proposal.options[proposal.recommended].targets[0]


# S1

def test_s1_identical_copy_is_a_leftover_and_shows_the_copy(one, world):
    proposal = one({"cokolwiek.docx": PO_TASK})
    assert proposal.situation == "S1" and not proposal.question
    assert proposal.group == "Leftovers"
    assert proposal.copies == [world.vault / "PO/Materiały/PO_lab5_zad1_v3.docx"]


def test_s1_offers_uni_when_the_lab_is_recent_and_missing_there(one, world):
    proposal = one({"semafory.pdf": SEMAPHORES})
    assert recommended(proposal).leftover
    other = proposal.options[1].targets[0]
    assert other.uni == world.uni / "SO/Lab9/semafory.pdf" and other.vault is None


def test_s1_does_not_offer_uni_when_it_is_already_there(one, world):
    world.put(world.uni, {"SO/Lab9/semafory.pdf": SEMAPHORES})
    assert len(one({"semafory.pdf": SEMAPHORES}).options) == 1


# S2

def test_s2_same_text_with_other_line_endings(one, world):
    world.put(world.vault, {"SO/Lab 9 - semafory/litery.c": "int a;\r\nint b;\r\n"})
    proposal = one({"litery.c": "int a;\nint b;\n"})
    assert proposal.situation == "S2" and not proposal.question
    assert proposal.label == "Same text, different line endings"
    assert proposal.copies[0].name == "litery.c"


def test_s2_does_not_apply_to_shell_scripts(one, world):
    world.put(world.vault, {"SO/Lab 9 - semafory/skrypt.sh": "gcc a.c\r\n./a.out\r\n"})
    assert one({"skrypt.sh": "gcc a.c\n./a.out\n"}).question


# S3

@pytest.mark.parametrize("name", [
    "ExampleBrowserSetup-1.0.exe", "install_tool.EXE", "Program.msi", "Program.msix",
])
def test_s3_installers(one, name):
    proposal = one({name: b"MZ"})
    assert (proposal.situation, proposal.question, proposal.group) == ("S3", False, "Leftovers")


def test_s3_empty_file(one):
    assert one({"New Text Document.txt": b""}).situation == "S3"


@pytest.mark.parametrize("name", ["prog.exe", "prog.o"])
def test_s3_program_built_from_the_source_beside_it(plan, name):
    by_name = {p.items[0].name: p for p in plan({name: b"MZ", "prog.cpp": "int x;"}).proposals}
    assert by_name[name].situation == "S3"
    assert "prog.cpp" in by_name[name].reason


@pytest.mark.parametrize("name", ["prog.exe", "prog.o"])
def test_program_without_its_source_is_a_question(one, name):
    assert one({name: b"MZ"}).question


# S4

def test_s4_folder_and_zip_with_only_known_files(plan):
    result = plan({
        "stare/main1.cpp": CODE, "stare/zadanie.docx": PO_TASK, "stare/desktop.ini": "x",
        "stare.zip": archive({"a/main1.cpp": CODE, "zadanie.docx": PO_TASK}),
    })
    assert {(p.items[0].name, p.situation, p.question) for p in result.proposals} == {
        ("stare", "S4", False), ("stare.zip", "S4", False)}


def test_s4_empty_folder(one, world):
    (world.desktop / "Nowy folder").mkdir(parents=True)
    assert one({}).situation == "S4"


def test_folder_with_a_shortcut_is_never_a_leftover_without_asking(one):
    assert one({"stare/zadanie.docx": PO_TASK, "stare/App.lnk": b"L"}).question


@pytest.mark.parametrize("data", [b"not a zip"])
def test_zip_that_cannot_be_checked_is_a_question(one, data):
    proposal = one({"a.zip": data})
    assert proposal.question and "damaged" in proposal.reason


# S5

PROJECT = {
    "LAB4/LAB4.uvproj": "<Project/>", "LAB4/main.c": "#include <REGX52.H>\nvoid wyswietlacz() {}",
    "LAB4/Objects/main.obj": b"\0obj", "LAB4/Listings/main.lst": "listing",
    "LAB4/Project Backups/main.c": "old", "LAB4/schemat.png": b"\x89PNG",
}


def test_s5_project_goes_whole_to_uni_and_its_sources_to_the_vault(one, world):
    world.put(world.vault, {"SWB/Lab 4 - wyswietlacz/notatka.md": "x"})
    proposal = one({name.replace("LAB4/", "LAB4 SWB/", 1): d for name, d in PROJECT.items()})
    target = recommended(proposal)
    assert proposal.situation == "S5" and proposal.question
    assert target.uni == world.uni / "SWB/LAB4 SWB"
    assert dict(target.members) == {
        "main.c": world.vault / "SWB/Lab 4 - wyswietlacz/main.c",
        "schemat.png": world.vault / "SWB/Lab 4 - wyswietlacz/schemat.png"}


def test_s5_project_for_an_existing_uni_lab_goes_inside_it(one, world):
    proposal = one({"SWB lab3 dom/a.uvproj": "<P/>", "SWB lab3 dom/b.c": "int nowe;"})
    assert recommended(proposal).uni == world.uni / "SWB/lab3swb/SWB lab3 dom"


def test_s5_project_with_only_known_files_is_a_leftover(one, world):
    world.put(world.uni, {"SWB/lab3swb/main.c": "int x;"})
    assert one({"kopia/LAB3.uvproj": "<Project/>", "kopia/main.c": "int x;"}).situation == "S4"


# S6

def test_s6_only_copy_lists_the_files_that_exist_nowhere_else(one):
    proposal = one({"PO_lab5.zip": archive({"main1.cpp": CODE, "stary.cpp": "class Stary {};"})})
    assert proposal.situation == "S6" and proposal.question
    assert proposal.label == "Only copy"
    assert proposal.only_copies == ["stary.cpp"]


def test_two_desktop_twins_are_not_safe_copies(plan):
    files = {"Zad1/a.cpp": "int a;", "Zad1.zip": archive({"a.cpp": "int a;"}), "a.cpp": "int a;",
             "b.cpp": "int a;"}
    result = plan(files)
    assert len(result.proposals) == 4 or any(len(p.items) > 1 for p in result.proposals)
    assert all(p.question for p in result.proposals)
    twins = [p for p in result.proposals if p.situation == "S6"]
    assert all("Zad1" in p.reason and "Desktop" in p.reason for p in twins) and len(twins) == 2


def test_file_known_only_from_a_vault_zip_is_not_a_safe_copy(one, world):
    world.put(world.vault, {"PO/Lab 5 - Sklep/oddane.zip": archive({"x.cpp": "int unikat;"})})
    assert one({"x.cpp": "int unikat;"}).question


# S7

def test_s7_big_university_file_goes_to_uni_never_to_the_vault(one, world, monkeypatch):
    monkeypatch.setattr(decide, "MAX_VAULT_SIZE", 100)
    proposal = one({"SO_Lab9_nagranie.mp4": b"v" * 200})
    assert proposal.situation == "S7"
    assert recommended(proposal).uni == world.uni / "SO/Lab9/SO_Lab9_nagranie.mp4"
    assert all(t.vault is None for o in proposal.options for t in o.targets)


def test_s7_big_unknown_file_is_a_question(one, monkeypatch):
    monkeypatch.setattr(decide, "MAX_VAULT_SIZE", 100)
    proposal = one({"film.mp4": b"v" * 200})
    assert proposal.question
    assert all(t.vault is None for o in proposal.options for t in o.targets)


# S8

def test_s8_newer_file_with_a_name_from_the_vault(one, world):
    old = world.vault / "SO/Lab 6 - wątki/sprawozdanie_watki.docx"
    proposal = one({"sprawozdanie_watki.docx": docx("Sprawozdanie: wątki", "Wersja końcowa")})
    assert proposal.situation == "S8" and proposal.question
    assert labels(proposal)[:3] == ["Replace", "Keep both", "Leftover"]
    assert recommended(proposal).replaces == recommended(proposal).vault == old
    assert proposal.options[1].targets[0].vault == old.with_name("sprawozdanie_watki (2).docx")
    assert "newer" in proposal.reason and "2026-12-22" in proposal.reason


def test_s8_older_file_is_not_recommended_as_a_replacement(one, world):
    world.put(world.vault, {"SO/Lab 6 - wątki/sprawozdanie_watki.docx": docx("Nowe")}, age_days=-1)
    proposal = one({"sprawozdanie watki (1).docx": docx("Sprawozdanie: wątki", "Stare")})
    assert proposal.options[proposal.recommended].label == "Keep both"


# S9

def test_s9_three_printouts_share_one_card(one, world):
    proposal = one({"Lab6.1.pdf": pdf(TASK_SHEET, note="1"), "4564564.pdf": pdf(TASK_SHEET, note="2"),
                    "lab6.pdf": pdf("")})
    assert proposal.situation == "S9" and proposal.question
    assert {i.name for i in proposal.items} == {"Lab6.1.pdf", "4564564.pdf", "lab6.pdf"}
    assert "lab6.pdf" in proposal.reason and "could not read" in proposal.reason
    option = proposal.options[proposal.recommended]
    kept = [t for t in option.targets if not t.leftover]
    assert len(kept) == 1
    assert kept[0].vault == world.vault / "AOK/Lab 6 - WinDLX arytmetyka/Zadanie Lab6.pdf"
    assert kept[0].uni == world.uni / "AOK/LAB6/Zadanie Lab6.pdf"
    kept_item = proposal.items[option.targets.index(kept[0])]
    assert kept_item.name != "lab6.pdf"


@pytest.mark.parametrize("other", [
    {"lab6.pdf": pdf("", "")},          # another number of pages
    {"lab5.pdf": pdf("")},              # another lab
    {"skan.pdf": pdf("")},              # no lab at all
])
def test_s9_unreadable_pdf_joins_only_with_the_same_lab_and_pages(plan, other):
    result = plan({"Lab6.1.pdf": pdf(TASK_SHEET, note="1"),
                   "4564564.pdf": pdf(TASK_SHEET, note="2"), **other})
    assert sorted(len(p.items) for p in result.proposals) == [1, 2]


def test_s9_same_text_as_a_vault_file(one, world):
    world.put(world.vault, {"AOK/Lab 6 - WinDLX arytmetyka/Zadanie.pdf": pdf(TASK_SHEET, note="1")})
    proposal = one({"4564564.pdf": pdf(TASK_SHEET, note="2")})
    assert proposal.situation == "S9" and proposal.question
    assert proposal.copies[0].name == "Zadanie.pdf"
    assert recommended(proposal).leftover


# S10

def test_s10_recent_lab_goes_to_the_vault_and_uni(one, world):
    proposal = one({"sprawozdanie_muteksy.docx": docx("Sprawozdanie: muteksy")})
    assert proposal.situation == "S10" and not proposal.question
    assert proposal.group == "Vault + UNI"
    target = recommended(proposal)
    assert target.vault == world.vault / "SO/Lab 8 - muteksy/sprawozdanie_muteksy.docx"
    assert target.uni == world.uni / "SO/Lab8/sprawozdanie_muteksy.docx"
    assert not target.leftover


def test_s10_older_lab_goes_to_the_vault_and_the_original_is_a_leftover(one, world):
    proposal = one({"SO_Lab7_notatki.txt": "sygnaly"})
    target = recommended(proposal)
    assert proposal.group == "Vault"
    assert target.vault == world.vault / "SO/Lab 7 - sygnały/SO_Lab7_notatki.txt"
    assert target.uni is None and target.leftover


def test_s10_teaching_material(one, world):
    target = recommended(one({"Etapy potoku.pdf": pdf(
        "Etapy potoku DLX\nIF ID EX MEM WB\nZaleznosci danych w WinDLX")}))
    assert target.vault == world.vault / "AOK/Materiały/Etapy potoku.pdf"
    assert target.uni == world.uni / "AOK/LAB6/Etapy potoku.pdf"


def test_s10_task_folder(one, world):
    target = recommended(one({"PO lab5 zad2 zrzut.png": b"\x89PNG"}))
    assert target.vault == world.vault / "PO/Lab 5 - Sklep/Zad2/PO lab5 zad2 zrzut.png"


def test_s10_name_taken_in_uni_gets_a_number(one, world):
    world.put(world.uni, {"SO/Lab8/sprawozdanie_muteksy.docx": docx("inne")})
    target = recommended(one({"sprawozdanie_muteksy.docx": docx("Sprawozdanie: muteksy")}))
    assert target.uni.name == "sprawozdanie_muteksy (2).docx"


def test_s10_meaningless_name_gets_a_better_one(one, world):
    proposal = one({"4564564.pdf": pdf(TASK_SHEET)})
    assert recommended(proposal).vault.name == "Zadanie Lab6.pdf"
    assert "4564564" not in recommended(proposal).uni.name


def test_source_files_are_never_renamed(one, world):
    assert recommended(one({"PO lab5 zad2 1.cpp": "int nowe;"})).vault.name == "PO lab5 zad2 1.cpp"


def test_several_folders_for_one_lab_are_a_question(one, world):
    for folder in ("Lab 3 - Kolekcje", "Lab 3 - Lista"):
        (world.vault / "PO" / folder).mkdir()
    proposal = one({"PO lab3 raport.docx": docx("Sprawozdanie")})
    assert proposal.question
    assert {o.targets[0].vault.parent.name for o in proposal.options if o.targets[0].vault} == {
        "Lab 3 - Kolekcje", "Lab 3 - Lista"}


# S11

def test_s11_new_lab_is_asked_once_for_all_its_files(one, world):
    proposal = one({"SO_Lab10_kolejki.pdf": pdf("Kolejki komunikatow msgget"),
                    "SO_Lab10_program.c": "int main() { msgget(); }"})
    assert proposal.situation == "S11" and proposal.question
    assert proposal.new_folder == world.vault / "SO/Lab 10 - kolejki"
    targets = proposal.options[proposal.recommended].targets
    assert [t.vault for t in targets] == [proposal.new_folder / i.name for i in proposal.items]
    assert [t.uni for t in targets] == [world.uni / "SO/Lab10" / i.name for i in proposal.items]


def test_s11_without_a_topic(one, world):
    assert one({"SO_Lab10.txt": "abc"}).new_folder == world.vault / "SO/Lab 10"


# S12, S13

def test_s12_personal_file(one, world):
    proposal = one({"IMG_2041.jpg": b"\xff\xd8photo"})
    assert proposal.situation == "S12" and proposal.question
    assert labels(proposal) == ["Personal folder", "Keep on the Desktop", "Leftover"]
    assert recommended(proposal).personal == world.settings.personal / "IMG_2041.jpg"


def test_s13_unclear_file(one):
    proposal = one({"lab6.pdf": pdf("")})
    assert proposal.situation == "S13" and proposal.question
    assert proposal.options[proposal.recommended].label == "Keep on the Desktop"


def test_s13_suggests_the_place_its_text_points_to(one, world):
    proposal = one({"prog.c": "#include <REGX52.H>\nvoid timer0() interrupt 1 { P1 = 0; }"})
    assert proposal.situation == "S13" and proposal.question
    assert recommended(proposal).vault == world.vault / "SWB/Lab 3/prog.c"


# Every plan

def test_a_leftover_without_a_question_always_has_a_copy_or_is_junk(plan):
    from tests.world import DESKTOP
    for proposal in plan(DESKTOP).proposals:
        target = recommended(proposal)
        if not proposal.question and target.leftover and target.vault is None:
            assert proposal.copies or proposal.situation in ("S3", "S4")


def test_two_files_never_share_a_destination(plan):
    result = plan({"SO Lab8.txt": "a", "SO_Lab8.txt": "b", "SO-Lab8.txt": "c"})
    targets = [recommended(p) for p in result.proposals]
    for place in ("vault", "uni"):
        paths = [str(getattr(t, place)).casefold() for t in targets if getattr(t, place)]
        assert len(paths) == len(set(paths)) > 0




def test_s9_every_choice_gives_the_same_name(one):
    proposal = one({"Lab6.1.pdf": pdf(TASK_SHEET, note="1"), "4564564.pdf": pdf(TASK_SHEET, note="2")})
    kept = [t.vault.name for o in proposal.options for t in o.targets if t.vault]
    assert kept == ["Zadanie Lab6.pdf"] * 2


def test_certain_files_get_their_names_before_questions_do(plan, world):
    result = plan({"Lab6.1.pdf": pdf(TASK_SHEET, note="1"), "4564564.pdf": pdf(TASK_SHEET, note="2"),
                   "AOK Zadanie Lab6.pdf": pdf("AOK\nZadanie WinDLX zupelnie inne")})
    certain, = result.certain
    assert recommended(certain).vault.name == "AOK Zadanie Lab6.pdf"
    names = [t.vault.name for o in result.questions[0].options for t in o.targets if t.vault]
    assert names == ["Zadanie Lab6.pdf"] * 2


def test_a_question_does_not_take_the_name_of_a_certain_file(plan):
    result = plan({"4564564.pdf": pdf(TASK_SHEET, note="1"), "4564565.pdf": pdf(TASK_SHEET, note="2"),
                   "5.pdf": pdf("Laboratorium 6 WinDLX\nPolecenie: petla po wektorze w DLX, rejestry")})
    certain, = result.certain
    assert recommended(certain).vault.name == "Zadanie Lab6.pdf"
    assert {t.vault.name for o in result.questions[0].options for t in o.targets if t.vault} == {
        "Zadanie Lab6 (2).pdf"}
