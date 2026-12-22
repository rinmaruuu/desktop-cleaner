import os
import subprocess
from pathlib import Path

import pytest

from desktop_cleaner import cleanup, guard, ops
from desktop_cleaner.cleanup import Refusal, build_jobs, run_cleanup
from tests.cleaning import answer, clean, contents, data_folder, owner_files, plan_for
from tests.documents import archive, docx, pdf
from tests.test_desktop import lock  # noqa: F401  (fixture)
from tests.world import CODE, PO_TASK, SEMAPHORES

REPORT = docx("Sprawozdanie: muteksy", "Moje")


@pytest.fixture
def world(world):
    return world.with_archive()


def left(summary):
    return {path.name: reason for path, reason in summary.left}


def test_file_goes_to_the_vault_and_uni(world):
    world.put(world.desktop, {"sprawozdanie_muteksy.docx": REPORT})
    summary = clean(world)
    assert (world.vault / "SO/Lab 8 - muteksy/sprawozdanie_muteksy.docx").read_bytes() == REPORT
    assert (world.uni / "SO/Lab8/sprawozdanie_muteksy.docx").read_bytes() == REPORT
    assert os.listdir(world.desktop) == ["UNI"]
    moved, = summary.moved
    assert moved.path.name == "sprawozdanie_muteksy.docx"
    assert moved.places == [world.vault / "SO/Lab 8 - muteksy/sprawozdanie_muteksy.docx",
                            world.uni / "SO/Lab8/sprawozdanie_muteksy.docx"]
    assert summary.left == []


def test_leftover_and_older_lab(world):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES, "SO_Lab7_notatki.txt": "sygnaly"})
    clean(world)
    leftovers = world.settings.leftovers
    assert sorted(os.listdir(leftovers)) == ["SO_Lab7_notatki.txt", "semafory.pdf"]
    assert (world.vault / "SO/Lab 7 - sygnały/SO_Lab7_notatki.txt").read_text() == "sygnaly"


def test_replace_moves_the_old_version_to_the_backup(world):
    old = world.vault / "SO/Lab 6 - wątki/sprawozdanie_watki.docx"
    before, new = old.read_bytes(), docx("Sprawozdanie: wątki", "Nowe")
    world.put(world.desktop, {"sprawozdanie_watki.docx": new})
    clean(world, {"sprawozdanie_watki.docx": "Replace"})
    assert old.read_bytes() == new
    backup, = [p for p in data_folder(world).rglob("*.docx")]
    assert backup.read_bytes() == before
    assert "backups" in backup.parts


def test_keep_both(world):
    world.put(world.desktop, {"sprawozdanie_watki.docx": docx("Sprawozdanie: wątki", "Nowe")})
    clean(world, {"sprawozdanie_watki.docx": "Keep both"})
    assert len(list((world.vault / "SO/Lab 6 - wątki").glob("sprawozdanie*.docx"))) == 2


def test_name_taken_in_the_leftovers_gets_a_number(world):
    world.put(world.settings.leftovers, {"semafory.pdf": b"older leftover"})
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    clean(world)
    assert (world.settings.leftovers / "semafory.pdf").read_bytes() == b"older leftover"
    assert (world.settings.leftovers / "semafory (2).pdf").read_bytes() == SEMAPHORES


def test_folder_zip_and_project(world):
    world.put(world.desktop, {
        "stare/main1.cpp": CODE, "stare/desktop.ini": "x",
        "PO_lab5.zip": archive({"a.cpp": "int a;"}),
        "LAB4 SWB/LAB4.uvproj": "<P/>", "LAB4 SWB/main.c": "void nowe() {}",
        "LAB4 SWB/Objects/main.obj": b"\0"})
    clean(world)
    assert (world.settings.leftovers / "stare/desktop.ini").exists()
    assert (world.uni / "PO/lab5/PO_lab5.zip").exists()
    assert (world.uni / "SWB/LAB4 SWB/Objects/main.obj").exists()
    assert (world.vault / "SWB/Lab 4/main.c").read_text() == "void nowe() {}"
    assert not list(world.vault.rglob("*.obj"))
    assert os.listdir(world.desktop) == ["_do_usuniecia", "UNI"] or \
        sorted(os.listdir(world.desktop)) == ["UNI", "_do_usuniecia"]


def test_personal_folder_on_another_drive(world, monkeypatch):
    monkeypatch.setattr(ops, "same_drive", lambda a, b: "Documents" not in f"{a}{b}")
    world.put(world.desktop, {"IMG_2041.jpg": b"photo", "wakacje/a.jpg": b"a", "wakacje/b/c.jpg": b"c"})
    clean(world, {"wakacje": "Personal folder"})
    assert (world.settings.personal / "IMG_2041.jpg").read_bytes() == b"photo"
    assert (world.settings.personal / "wakacje/b/c.jpg").read_bytes() == b"c"
    assert os.listdir(world.desktop) == ["UNI"]


def test_skipped_and_kept_files_stay(world):
    world.put(world.desktop, {"IMG_1.jpg": b"1", "IMG_2.jpg": b"2"})
    before = owner_files(world)
    summary = clean(world, {"IMG_1.jpg": None, "IMG_2.jpg": "Keep on the Desktop"})
    assert owner_files(world) == before
    assert set(left(summary)) == {"IMG_1.jpg", "IMG_2.jpg"}


# The second check, right before acting

def test_file_changed_since_the_scan_is_left_alone(world):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES, "SO_Lab8.txt": "a"})
    plan = plan_for(world)
    (world.desktop / "semafory.pdf").write_bytes(b"my new notes")
    summary = clean(world, plan=plan)
    assert (world.desktop / "semafory.pdf").read_bytes() == b"my new notes"
    assert "changed" in left(summary)["semafory.pdf"]
    assert (world.uni / "SO/Lab8/SO_Lab8.txt").exists()


def test_change_that_keeps_size_and_time_is_noticed(world):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    plan = plan_for(world)
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES[:-1] + b"X"})
    assert "changed" in left(clean(world, plan=plan))["semafory.pdf"]


@pytest.mark.parametrize("change", ["gone", "edited"])
def test_leftover_whose_copy_disappeared_is_left_alone(world, change):
    copy = world.vault / "SO/Lab 9 - semafory/semafory.pdf"
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES, "kopia/semafory.pdf": SEMAPHORES})
    plan = plan_for(world)
    time = copy.stat().st_mtime
    copy.unlink()
    if change == "edited":
        copy.write_bytes(SEMAPHORES[:-1] + b"X")
        os.utime(copy, (time, time))
    summary = clean(world, plan=plan)
    assert (world.desktop / "semafory.pdf").exists() and (world.desktop / "kopia").exists()
    assert "copy" in left(summary)["semafory.pdf"] and "copy" in left(summary)["kopia"]


def test_file_added_to_a_folder_since_the_scan(world):
    world.put(world.desktop, {"kopia/semafory.pdf": SEMAPHORES})
    plan = plan_for(world)
    world.put(world.desktop, {"kopia/nowe.txt": "new"})
    assert "changed" in left(clean(world, plan=plan))["kopia"]


def test_file_deleted_by_the_owner_since_the_scan(world):
    world.put(world.desktop, {"IMG_1.jpg": b"1"})
    plan = plan_for(world)
    (world.desktop / "IMG_1.jpg").unlink()
    assert "no longer" in left(clean(world, plan=plan))["IMG_1.jpg"]


def test_locked_file_is_left_alone_and_the_rest_goes_on(world, lock):  # noqa: F811
    world.put(world.desktop, {"SO_Lab8 a.txt": "a", "SO_Lab8 b.txt": "b"})
    plan = plan_for(world)
    lock(world.desktop / "SO_Lab8 a.txt")
    summary = clean(world, plan=plan)
    assert "open" in left(summary)["SO_Lab8 a.txt"]
    assert not list(world.vault.rglob("SO_Lab8 a*"))
    assert (world.uni / "SO/Lab8/SO_Lab8 b.txt").exists()


def test_name_taken_since_the_scan(world):
    world.put(world.desktop, {"SO_Lab8.txt": "mine"})
    plan = plan_for(world)
    world.put(world.vault, {"SO/Lab 8 - muteksy/SO_Lab8.txt": "other"})
    summary = clean(world, plan=plan)
    assert "already" in left(summary)["SO_Lab8.txt"]
    assert (world.vault / "SO/Lab 8 - muteksy/SO_Lab8.txt").read_text() == "other"
    assert (world.desktop / "SO_Lab8.txt").read_text() == "mine"


def test_failure_halfway_puts_the_file_back(world, monkeypatch):
    """The vault copy succeeds and the move to UNI fails: nothing of this file may remain."""
    world.put(world.desktop, {"sprawozdanie_watki.docx": docx("Sprawozdanie: wątki", "Nowe"),
                              "SO_Lab8.txt": "b"})
    before = owner_files(world)
    original = ops.move

    def fail(source, target, *rest):
        if Path(source).name == "sprawozdanie_watki.docx" and Path(target).parent.name == \
                "_do_usuniecia":
            raise PermissionError(13, "Access is denied")
        return original(source, target, *rest)

    monkeypatch.setattr(ops, "move", fail)
    summary = clean(world, {"SO_Lab8.txt": None})
    assert "denied" in left(summary)["sprawozdanie_watki.docx"]
    assert owner_files(world) == before


def test_big_file_never_reaches_the_vault(world, monkeypatch):
    world.put(world.desktop, {"SO_Lab8.txt": "b" * 200})
    plan = plan_for(world)
    monkeypatch.setattr(cleanup, "MAX_VAULT_SIZE", 100)
    assert "too big" in left(clean(world, plan=plan))["SO_Lab8.txt"]


# Before starting

def test_not_enough_space_stops_before_anything_changes(world, monkeypatch):
    world.put(world.desktop, {"SO_Lab8.txt": "b"})
    before = owner_files(world)
    monkeypatch.setattr(cleanup, "free_space", lambda path: 10)
    with pytest.raises(Refusal, match="space"):
        clean(world)
    assert owner_files(world) == before


def git(folder, *arguments, check=True):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", "-C", str(folder), *arguments],
                          check=check, capture_output=True, text=True)


@pytest.fixture
def repository(world):
    (world.vault / ".git/HEAD").unlink()
    (world.vault / ".git").rmdir()
    note = world.vault / "konflikt.md"
    git(world.vault, "init", "-q", "-b", "main")
    for branch, text in (("main", "a"), ("other", "b"), ("main", "c")):
        if branch == "other":
            git(world.vault, "checkout", "-q", "-b", "other")
        elif text == "c":
            git(world.vault, "checkout", "-q", "main")
        note.write_text(text)
        git(world.vault, "add", "konflikt.md")
        git(world.vault, "commit", "-qm", text)
    return world.vault


def test_healthy_repository_is_no_problem(repository):
    assert guard.vault_problem(repository) is None


def test_folder_without_git_is_no_problem(tmp_path):
    assert guard.vault_problem(tmp_path) is None


@pytest.mark.parametrize("command, word", [
    (("merge", "other"), "merge"), (("rebase", "other"), "rebase"),
    (("cherry-pick", "other"), "cherry-pick"),
])
def test_unfinished_operation(repository, command, word):
    git(repository, *command, check=False)
    assert word in guard.vault_problem(repository)


def test_conflict_without_a_merge_in_progress(repository):
    (repository / "konflikt.md").write_text("stashed")
    git(repository, "stash")
    (repository / "konflikt.md").write_text("d")
    git(repository, "commit", "-qam", "d")
    git(repository, "stash", "pop", check=False)
    assert "conflict" in guard.vault_problem(repository)


def test_running_git_is_waited_for_and_then_reported(repository, monkeypatch):
    monkeypatch.setattr(guard, "WAIT", 0.1)
    (repository / ".git/index.lock").write_text("")
    assert "Git" in guard.vault_problem(repository)


def test_checking_the_repository_changes_nothing(repository, world):
    before = world.snapshot()
    guard.vault_problem(repository)
    assert world.snapshot() == before


def test_vault_with_a_conflict_is_not_written_but_the_rest_is_done(world, repository):
    git(repository, "merge", "other", check=False)
    world.put(world.desktop, {"SO_Lab8.txt": "vault", "IMG_1.jpg": b"1", "semafory.pdf": SEMAPHORES})
    before = {p: s for p, s in owner_files(world).items() if p.startswith("Notes")}
    summary = clean(world)
    assert {p: s for p, s in owner_files(world).items() if p.startswith("Notes")} == before
    assert "merge" in left(summary)["SO_Lab8.txt"]
    assert (world.desktop / "SO_Lab8.txt").exists()
    assert (world.settings.personal / "IMG_1.jpg").exists()
    assert (world.settings.leftovers / "semafory.pdf").exists()


def test_reminder_when_obsidian_is_closed(world, monkeypatch):
    world.put(world.desktop, {"SO_Lab8.txt": "a"})
    monkeypatch.setattr(cleanup.winfs, "is_running", lambda name: False)
    assert clean(world).open_obsidian


def test_running_programs_are_found():
    assert cleanup.winfs.is_running("python.exe")
    assert not cleanup.winfs.is_running("no-such-program.exe")


# Hard rules hold even for a wrong plan

def test_leftover_without_question_needs_a_copy(world):
    world.put(world.desktop, {"IMG_1.jpg": b"only copy"})
    plan = plan_for(world)
    proposal, = plan.proposals
    proposal.situation, proposal.question = "S1", False
    summary = run_cleanup(build_jobs(plan, answer(plan, {"IMG_1.jpg": "Leftover"}), world.settings),
                          world.settings, data_folder(world))
    assert "copy" in left(summary)["IMG_1.jpg"]
    assert (world.desktop / "IMG_1.jpg").exists()


def test_nothing_to_do_makes_no_journal(world):
    clean(world)
    assert not (data_folder(world) / "journal").exists()


def test_group_keeps_one_file(world):
    text = "Laboratorium 6 WinDLX\nZadanie\nPetla po wektorze DLX"
    world.put(world.desktop, {"Lab6.1.pdf": pdf(text, note="1"), "123123.pdf": pdf(text, note="2")})
    clean(world, {"Lab6.1.pdf": "Keep Lab6.1.pdf"})
    assert (world.vault / "AOK/Lab 6 - WinDLX arytmetyka/Zadanie Lab6.pdf").read_bytes() == \
        pdf(text, note="1")
    assert contents(world.settings.leftovers) and not (world.desktop / "123123.pdf").exists()


def test_source_task(world):
    world.put(world.desktop, {"PO lab5 zad1 v3.docx": PO_TASK})
    clean(world, {"PO lab5 zad1 v3.docx": "UNI"})
    assert (world.uni / "PO/lab5/PO lab5 zad1 v3.docx").exists()
