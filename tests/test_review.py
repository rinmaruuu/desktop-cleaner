import os

import pytest

from desktop_cleaner.cleanup import build_jobs, run_cleanup, undo_last, undoable
from desktop_cleaner.remember import Memory
from desktop_cleaner.review import Review
from tests.cleaning import data_folder, look, plan_for
from tests.documents import docx, pdf
from tests.world import SEMAPHORES, TASK_SHEET

NEW_REPORT = docx("Sprawozdanie: wątki", "Nowe")


@pytest.fixture
def world(world):
    return world.with_archive()


@pytest.fixture
def memory(tmp_path):
    return Memory(tmp_path / "answers.json")


def review_of(world, memory=None):
    return Review(plan_for(world), world.settings, memory)


def card_for(review, name):
    return next(c for c in review.cards if name in [i.name for i in c.proposal.items])


def labels(card):
    return [o.label for o in card.options]


def clean(world, review):
    return run_cleanup(build_jobs(review.plan, review.choices(), world.settings), world.settings,
                       data_folder(world))


# Answering

def test_cleanup_waits_for_every_answer(world):
    world.put(world.desktop, {"IMG_1.jpg": b"1", "IMG_2.jpg": b"2", "semafory.pdf": SEMAPHORES})
    review = review_of(world)
    assert [len(review.questions), len(review.ready), review.unanswered] == [2, 1, 2]
    assert not review.can_clean
    review.questions[0].choose(0)
    assert not review.can_clean
    review.questions[1].skip()
    assert review.can_clean
    clean(world, review)
    assert sorted(os.listdir(world.desktop)) == ["IMG_2.jpg", "UNI", "_do_usuniecia"]


def test_nothing_to_clean(world):
    assert not review_of(world).can_clean
    world.put(world.desktop, {"IMG_1.jpg": b"1"})
    review = review_of(world)
    review.cards[0].skip()
    assert not review.can_clean and review.unanswered == 0


def test_certain_proposal_can_be_excluded_and_included(world):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES, "SO_Lab8.txt": "so"})
    review = review_of(world)
    card = card_for(review, "semafory.pdf")
    card.skip()
    clean(world, review)
    assert (world.desktop / "semafory.pdf").exists()
    card.choose(card.proposal.recommended)
    assert card.chosen == 0


def test_every_destination_can_be_changed(world):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    review = review_of(world)
    card, = review.ready
    assert labels(card) == ["Vault + UNI", "Personal folder", "Leftover", "Keep on the Desktop"]
    assert card.group == "Vault + UNI"
    card.choose(labels(card).index("Personal folder"))
    assert card.group == "Personal"
    clean(world, review)
    assert (world.settings.personal / "SO_Lab8.txt").exists()


def test_only_copy_becomes_a_leftover_when_the_owner_says_so(world):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    review = review_of(world)
    card, = review.ready
    card.choose(labels(card).index("Leftover"))
    assert clean(world, review).left == []
    assert (world.settings.leftovers / "SO_Lab8.txt").exists()


def test_same_personal_name_twice_gets_a_number(world):
    """The extra destinations are not known to the plan, so they may collide."""
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    review = review_of(world)
    card, = review.ready
    card.choose(labels(card).index("Personal folder"))
    world.put(world.settings.personal, {})
    twin = type(card)(card.proposal, world.settings)
    twin.choose(1)
    jobs = build_jobs(review.plan, [card.choice(), twin.choice()], world.settings)
    assert len({job.move_to for job in jobs.jobs}) == 2


# Names

def test_name_can_be_edited(world):
    world.put(world.desktop, {"4564564.pdf": pdf(TASK_SHEET)})
    review = review_of(world)
    card, = review.cards
    assert card.can_rename and card.name == "Zadanie Lab6.pdf"
    card.rename("Petla.pdf")
    assert review.can_clean
    clean(world, review)
    assert (world.vault / "AOK/Lab 6 - WinDLX arytmetyka/Petla.pdf").exists()
    assert (world.uni / "AOK/LAB6/Petla.pdf").exists()


@pytest.mark.parametrize("name, word", [
    ("", "empty"), ("a/b.txt", "character"), ("a?.txt", "character"), ("a.txt ", "end"),
    ("CON.txt", "Windows"), ("a.pdf", ".txt"), ("x" * 252 + ".txt", "long"),
    ("istnieje.txt", "already"),
])
def test_bad_name_blocks_the_cleanup(world, name, word):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    world.put(world.vault, {"SO/Lab 8 - muteksy/istnieje.txt": "other"})
    review = review_of(world)
    card, = review.ready
    card.rename(name)
    assert word in card.problem and not review.can_clean
    card.rename("dobra nazwa.txt")
    assert card.problem == "" and review.can_clean


def test_two_files_with_one_edited_name(world):
    world.put(world.desktop, {"SO_Lab8 a.txt": "a!", "SO_Lab8 b.txt": "b!"})
    review = review_of(world)
    for card in review.ready:
        card.rename("ten sam.txt")
    assert not review.can_clean
    assert any("another file" in review.problem(card) for card in review.cards)


def test_names_taken_outside_the_vault_are_shown_too(world):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    world.put(world.uni, {"SO/Lab8/zajete.txt": "other"})
    world.put(world.settings.personal, {"SO_Lab8.txt": "other"})
    review = review_of(world)
    card, = review.ready
    card.rename("zajete.txt")
    assert "UNI already has zajete.txt" in card.problem
    card.choose(labels(card).index("Personal folder"))
    assert "already has SO_Lab8.txt" in card.problem and not review.can_clean
    card.rename("SO_Lab8 moje.txt")
    assert review.can_clean


def test_name_of_a_replaced_file_can_not_be_edited(world):
    world.put(world.desktop, {"sprawozdanie_watki.docx": NEW_REPORT})
    card, = review_of(world).cards
    card.choose(labels(card).index("Replace"))
    assert not card.can_rename


def test_new_lab_folder_can_be_edited(world):
    world.put(world.desktop, {"SO_Lab10_kolejki.txt": "a!", "SO_Lab10_kod.c": "int kod10;"})
    review = review_of(world)
    card, = review.questions
    assert card.folder_name == ""       # shown only for the answer that creates it
    card.choose(0)
    assert card.folder_name == "Lab 10 - kolejki"
    card.rename_folder("Lab 10: x")
    assert "character" in card.problem
    card.rename_folder("Lab 10 - kolejki komunikatów")
    clean(world, review)
    folder = world.vault / "SO/Lab 10 - kolejki komunikatów"
    assert sorted(os.listdir(folder)) == ["SO_Lab10_kod.c", "SO_Lab10_kolejki.txt"]


# Any other folder

def test_other_folder_in_the_vault(world):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    review = review_of(world)
    card, = review.ready
    assert card.send_to(world.vault / "PO/Materiały") == ""
    assert card.group == "Vault + UNI"
    clean(world, review)
    assert (world.vault / "PO/Materiały/SO_Lab8.txt").exists()
    assert (world.uni / "SO/Lab8/SO_Lab8.txt").exists()


def test_other_folder_for_a_file_without_a_place(world):
    world.put(world.desktop, {"IMG_1.jpg": b"1!", "IMG_2.jpg": b"2!"})
    review = review_of(world)
    first, second = review.questions
    assert first.send_to(world.uni / "SO") == "" and first.group == "UNI"
    assert second.send_to(world.vault / "SO") == "" and second.group == "Vault"
    clean(world, review)
    assert (world.uni / "SO/IMG_1.jpg").exists()
    assert (world.vault / "SO/IMG_2.jpg").exists()
    assert (world.settings.leftovers / "IMG_2.jpg").exists()


def test_other_folder_must_be_a_known_place(world):
    world.put(world.desktop, {"IMG_1.jpg": b"1!", "wakacje/a.jpg": b"a!"})
    review = review_of(world)
    card = card_for(review, "IMG_1.jpg")
    for place in (world.root / "elsewhere", world.settings.leftovers, world.vault / ".git",
                  world.desktop):
        assert card.send_to(place) != "" and card.chosen is None
    assert "folder" in card_for(review, "wakacje").send_to(world.vault / "SO")


def test_big_file_can_not_be_sent_to_the_vault(world, monkeypatch):
    world.put(world.desktop, {"IMG_1.jpg": b"1" * 200})
    monkeypatch.setattr("desktop_cleaner.review.MAX_VAULT_SIZE", 100)
    assert "big" in review_of(world).cards[0].send_to(world.vault / "SO")


# Remembered answers (section 6)

def remember(world, memory, files, name, label):
    world.put(world.desktop, files)
    review = review_of(world, memory)
    card = card_for(review, name)
    card.choose(labels(card).index(label))
    card.remember = True
    review.save_answers()
    for file in files:
        (world.desktop / file).unlink()


def test_answer_is_used_for_similar_files(world, memory, tmp_path):
    remember(world, memory, {"IMG_1.jpg": b"1!"}, "IMG_1.jpg", "Personal folder")
    world.put(world.desktop, {"IMG_22.jpg": b"22!", "IMG_3.png": b"3!", "foto.jpg": b"4!"})
    review = review_of(world, Memory(tmp_path / "answers.json"))
    card = card_for(review, "IMG_22.jpg")
    assert card in review.ready and card.remembered and card.group == "Personal"
    assert {c.proposal.items[0].name for c in review.questions} == {"IMG_3.png", "foto.jpg"}


def test_answer_without_the_checkbox_is_not_remembered(world, memory):
    world.put(world.desktop, {"IMG_1.jpg": b"1!"})
    review = review_of(world, memory)
    review.cards[0].choose(0)
    review.save_answers()
    assert memory.rules == []


def test_remembered_leftover_is_still_a_question(world, memory):
    remember(world, memory, {"IMG_1.jpg": b"1!"}, "IMG_1.jpg", "Leftover")
    world.put(world.desktop, {"IMG_2.jpg": b"only copy"})
    review = review_of(world, memory)
    card, = review.questions
    assert card.chosen is None and not review.can_clean
    assert card.options[card.recommended].label == "Leftover"


def test_remembered_leftover_among_copies_of_one_document_is_still_a_question(world, memory):
    text = "Laboratorium 6 WinDLX\nZadanie\nPetla po wektorze DLX"
    files = {"111.pdf": pdf(text, note="1"), "222.pdf": pdf(text, note="2")}
    remember(world, memory, files, "111.pdf", "Keep 111.pdf")
    world.put(world.desktop, {"333.pdf": pdf(text, note="3"), "444.pdf": pdf(text, note="4")})
    review = review_of(world, memory)
    assert len(review.questions) == 1 and review.unanswered == 1


def test_remembered_replace_only_for_a_newer_file(world, memory):
    name = "sprawozdanie_watki.docx"
    remember(world, memory, {name: NEW_REPORT}, name, "Replace")
    world.put(world.desktop, {name: docx("Sprawozdanie: wątki", "Jeszcze nowsze")})
    card, = review_of(world, memory).ready
    assert card.remembered and card.options[card.chosen].label == "Replace"
    world.put(world.desktop, {name: docx("Sprawozdanie: wątki", "Starsze")}, age_days=900)
    card, = review_of(world, memory).questions
    assert card.chosen is None


def test_new_answer_replaces_the_old_one_and_rules_can_be_deleted(world, memory, tmp_path):
    remember(world, memory, {"IMG_1.jpg": b"1!"}, "IMG_1.jpg", "Leftover")
    remember(world, memory, {"IMG_7.jpg": b"7!"}, "IMG_7.jpg", "Personal folder")
    rule, = memory.rules
    assert rule.answer == "Personal folder" and "IMG_7.jpg" in rule.example
    memory.delete(rule)
    assert Memory(tmp_path / "answers.json").rules == []


def test_subject_is_part_of_the_rule(world, memory):
    big = {"SO_Lab8 nagranie.txt": "a!"}
    remember(world, memory, {"SO_Lab10_x.txt": "x!"}, "SO_Lab10_x.txt", "UNI")
    world.put(world.desktop, big | {"AOK_Lab7_x.txt": "y!"})
    assert "AOK_Lab7_x.txt" in [c.proposal.items[0].name for c in review_of(world, memory).questions]


@pytest.mark.parametrize("data", [b"", b"{", b'[{"nonsense": 1}]', b'{"a": 1}'])
def test_damaged_answers_file_is_not_fatal(tmp_path, data):
    (tmp_path / "answers.json").write_bytes(data)
    assert Memory(tmp_path / "answers.json").rules == []


def test_own_folder_can_not_be_remembered(world, memory):
    world.put(world.desktop, {"IMG_1.jpg": b"1!"})
    review = review_of(world, memory)
    card, = review.cards
    card.send_to(world.uni / "SO")
    assert not card.can_remember
    card.remember = True
    review.save_answers()
    assert memory.rules == []


# Undo after the app was closed

def test_undoable_tells_when_the_last_cleanup_was(world):
    data = data_folder(world)
    assert undoable(data) is None
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    before, review = look(world)[0], review_of(world)
    clean(world, review)
    assert undoable(data).tzinfo is not None
    undo_last(world.settings, data)
    assert undoable(data) is None and look(world)[0] == before
