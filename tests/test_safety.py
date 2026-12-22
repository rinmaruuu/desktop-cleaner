"""Ways to lose, overwrite or misplace a file that an independent review found."""

import ctypes
import io
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from desktop_cleaner import cleanup, guard, ops, winfs
from desktop_cleaner.cleanup import (Refusal, build_jobs, finish_cleanup, pending, run_cleanup,
                                     undo_last)
from desktop_cleaner.journal import Journal
from desktop_cleaner.settings import check_places
from tests.cleaning import answer, clean, contents, data_folder, look, plan_for
from tests.documents import docx, pdf
from tests.world import CODE, SEMAPHORES, TASK_SHEET

NEW_REPORT = docx("Sprawozdanie: wątki", "Nowe")
OLD_REPORT = "SO/Lab 6 - wątki/sprawozdanie_watki.docx"
HOLIDAY = {"wakacje/a.jpg": b"a", "wakacje/b.jpg": b"b"}
PERSONAL = {"wakacje": "Personal folder"}


class Crash(BaseException):
    pass


@pytest.fixture
def world(world):
    return world.with_archive()


@pytest.fixture
def two_drives(monkeypatch):
    monkeypatch.setattr(ops, "same_drive", lambda a, b: False)


def jobs_for(world, answers=None):
    plan = plan_for(world)
    return build_jobs(plan, answer(plan, answers), world.settings)


def run(world, jobs):
    return run_cleanup(jobs, world.settings, data_folder(world))


def undo(world):
    return undo_last(world.settings, data_folder(world))


def left(summary):
    return {path.name: reason for path, reason in summary.left}


def crash_when_removing(monkeypatch, world, jobs, removals):
    """Stops the app after so many files of the source were removed."""
    original, count = ops._remove_file, [0]

    def remove(*arguments):
        if count[0] == removals:
            raise Crash
        count[0] += 1
        original(*arguments)
        if count[0] == removals:
            raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(ops, "_remove_file", remove)
        with pytest.raises(Crash):
            run(world, jobs)


def hold_open(path):
    """Another program that lets others read, but not move or change the file."""
    handle = winfs._kernel32.CreateFileW(str(path), 0x80000000, 1, None, 3, 0, None)
    return lambda: winfs._kernel32.CloseHandle(ctypes.c_void_p(handle))


# The only copy of a file

@pytest.mark.parametrize("ending", ["finish", "undo"])
@pytest.mark.parametrize("name, files, answers", [
    ("IMG_1.jpg", {"IMG_1.jpg": b"unique"}, None), ("wakacje", HOLIDAY, PERSONAL)])
def test_rename_lost_in_a_power_cut(world, two_drives, monkeypatch, ending, name, files, answers):
    """The other drive forgot the final name, while the source is already removed."""
    world.put(world.desktop, files)
    before, everything, _ = look(world)
    crash_when_removing(monkeypatch, world, jobs_for(world, answers), len(files))
    journal = Journal.latest(data_folder(world) / "journal")
    action = next(a for a in journal.actions(0) if a["op"] == "move")
    target = Path(action["target"])
    target.rename(target.with_name(cleanup.temporary_name(journal, action)))
    if ending == "finish":
        assert finish_cleanup(world.settings, data_folder(world)).left == []
        assert (world.settings.personal / name).exists()
    else:
        assert undo(world).problems == []
        assert look(world)[0] == before
    _, found, unfinished = look(world)
    assert everything <= found and not unfinished


def test_work_saved_just_before_the_source_is_removed(world, two_drives, monkeypatch):
    world.put(world.desktop, {"IMG_1.jpg": b"old"})
    jobs, source = jobs_for(world), world.desktop / "IMG_1.jpg"
    original = ops._remove_file

    def late(*arguments):
        source.write_bytes(b"new work")
        original(*arguments)

    monkeypatch.setattr(ops, "_remove_file", late)
    assert "changed" in left(run(world, jobs))["IMG_1.jpg"]
    assert source.read_bytes() == b"new work"
    assert not (world.settings.personal / "IMG_1.jpg").exists()


def test_source_can_not_be_changed_while_it_is_checked_and_removed(tmp_path):
    file = tmp_path / "a.txt"
    file.write_bytes(b"a")
    with winfs.held_for_removal(file) as (handle, _):
        with pytest.raises(PermissionError):
            file.open("ab")
        assert handle.read() == b"a"
    assert file.exists()


def test_note_saved_at_the_last_moment_is_kept(world, monkeypatch):
    note = world.vault / "SO/SO.md"
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    original = winfs.replace_file

    def late(target, *rest):
        note.write_bytes(note.read_bytes() + b"my new line")
        original(target, *rest)

    monkeypatch.setattr(winfs, "replace_file", late)
    summary = clean(world)
    assert note.read_bytes().endswith(b"my new line") and b"SO_Lab8" not in note.read_bytes()
    assert summary.missing_links and not look(world)[2]


def test_move_between_drives_keeps_streams_attributes_and_folder_times(world, two_drives):
    world.put(world.desktop, {"IMG_1.jpg": b"photo", "wakacje/s/a.jpg": b"holiday"})
    file, folder = world.desktop / "IMG_1.jpg", world.desktop / "wakacje"
    Path(f"{file}:notes").write_text("hidden text")
    os.utime(file, (1e9, 1e9))
    subprocess.run(["attrib", "+h", str(file)], check=True)
    for path in (folder / "s", folder):
        os.utime(path, (1e9, 1e9))
    subprocess.run(["attrib", "+r", str(folder)], check=True)

    def check(base):
        assert Path(f"{base / 'IMG_1.jpg'}:notes").read_text() == "hidden text"
        assert (base / "IMG_1.jpg").stat().st_file_attributes & 2
        assert [p.stat().st_mtime for p in (
            base / "IMG_1.jpg", base / "wakacje", base / "wakacje/s")] == [1e9] * 3
        assert (base / "wakacje").stat().st_file_attributes & 1

    clean(world, PERSONAL)
    check(world.settings.personal)
    assert undo(world).problems == []
    check(world.desktop)


def test_stream_that_can_not_be_kept_stops_the_move(tmp_path, two_drives, monkeypatch):
    source = tmp_path / "a.txt"
    source.write_bytes(b"a")
    Path(f"{source}:notes").write_text("hidden text")
    (tmp_path / "to").mkdir()

    def refuse(*_):
        raise OSError(22, "Invalid argument")

    monkeypatch.setattr(ops, "_copy_stream", refuse)
    with pytest.raises(ops.Refused, match="extra data"):
        ops.move(source, tmp_path / "to/a.txt", ops.content_of(source), "temp")
    assert Path(f"{source}:notes").read_text() == "hidden text"
    assert os.listdir(tmp_path / "to") == []


# Files the app did not create

def test_identical_file_that_appeared_in_the_vault_is_used(world):
    """Section 5.9: identical content, nothing to copy."""
    world.put(world.desktop, {"SO_Lab8.txt": "mine"})
    plan, place = plan_for(world), world.vault / "SO/Lab 8 - muteksy/SO_Lab8.txt"
    world.put(world.vault, {"SO/Lab 8 - muteksy/SO_Lab8.txt": "mine"})
    summary = clean(world, plan=plan)
    assert summary.left == [] and (world.uni / "SO/Lab8/SO_Lab8.txt").exists()
    assert undo(world).problems == []
    assert place.read_text() == "mine" and (world.desktop / "SO_Lab8.txt").exists()


@pytest.mark.parametrize("drives", ["same drive", "another drive"])
@pytest.mark.parametrize("base, theirs, mine, answers", [
    ("personal", {"IMG_1.jpg": b"1"}, {"IMG_1.jpg": b"1"}, None),
    ("uni", {"SO/Lab8/SO_Lab8.txt": "so"}, {"SO_Lab8.txt": "so"}, None),
    ("personal", {"wakacje/a.jpg": b"a"}, HOLIDAY, PERSONAL),
    ("personal", HOLIDAY, HOLIDAY, PERSONAL),
])
def test_identical_file_that_appeared_at_the_destination_stays(
        world, monkeypatch, drives, base, theirs, mine, answers):
    if drives == "another drive":
        monkeypatch.setattr(ops, "same_drive", lambda a, b: False)
    world.put(world.desktop, mine)
    plan = plan_for(world)
    world.put(getattr(world.settings, base), theirs)
    before = look(world)[0]
    assert "already" in str(clean(world, answers, plan=plan).left)
    assert look(world)[0] == before


def test_folder_that_appeared_meanwhile_stays(world, monkeypatch):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    jobs, original = jobs_for(world), ops.make_folder

    def late(path, *rest):
        path.mkdir()
        original(path, *rest)

    monkeypatch.setattr(ops, "make_folder", late)
    run(world, jobs)
    assert (world.uni / "SO/Lab8").is_dir() and (world.desktop / "SO_Lab8.txt").exists()


# A folder that was only partly moved

@pytest.mark.parametrize("ending", ["finish", "undo"])
def test_half_removed_folder_is_completed(world, two_drives, monkeypatch, ending):
    world.put(world.desktop, HOLIDAY)
    crash_when_removing(monkeypatch, world, jobs_for(world, PERSONAL), 1)
    world.put(world.settings.personal, {"wakacje/note.txt": "added by the owner"})
    result = finish_cleanup(world.settings, data_folder(world)) if ending == "finish" \
        else undo(world)
    assert sorted(os.listdir(world.desktop / "wakacje")) == ["a.jpg", "b.jpg"]
    assert (world.settings.personal / "wakacje/note.txt").exists()
    assert "stays" in str(result.left if ending == "finish" else result.problems)


def test_folder_that_changes_while_it_is_removed_stays_whole(world, two_drives, monkeypatch):
    world.put(world.desktop, HOLIDAY)
    jobs, original = jobs_for(world, PERSONAL), ops._remove_file

    def late(path, *rest):
        original(path, *rest)
        if path == world.desktop / "wakacje/a.jpg":
            path.with_name("b.jpg").write_bytes(b"edited")

    monkeypatch.setattr(ops, "_remove_file", late)
    assert "changed" in left(run(world, jobs))["wakacje"]
    assert (world.desktop / "wakacje/a.jpg").read_bytes() == b"a"
    assert (world.desktop / "wakacje/b.jpg").read_bytes() == b"edited"
    assert not (world.settings.personal / "wakacje").exists()


# Undo

@pytest.mark.parametrize("place", ["uni", "vault"])
def test_undo_can_be_repeated_after_a_temporary_problem(world, place):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    before = look(world)[0]
    clean(world)
    release = hold_open(world.uni / "SO/Lab8/SO_Lab8.txt" if place == "uni"
                        else world.vault / "SO/Lab 8 - muteksy/SO_Lab8.txt")
    try:
        assert undo(world).problems
    finally:
        release()
    assert pending(data_folder(world)) is None      # does not stand in the way of new scans
    assert undo(world).problems == []
    assert look(world)[0] == before
    with pytest.raises(Refusal):
        undo(world)


def test_new_cleanup_after_an_undo_with_problems(world):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    clean(world)
    world.put(world.desktop, {"semafory.pdf": b"another"})
    assert undo(world).problems
    assert [m.path.name for m in clean(world).moved] == ["semafory.pdf"]


@pytest.mark.parametrize("name, other", [("SO", "AOK"), ("AOK", "SO")])
def test_edited_note_does_not_keep_links_in_the_others(world, name, other):
    world.put(world.desktop, {"SO_Lab8.txt": "so", "AOK_Lab6_x.txt": "aok"})
    before, summary = look(world)[0], clean(world)
    assert {n.name for n in summary.linked} == {"SO.md", "AOK.md"}
    note = world.vault / name / f"{name}.md"
    note.write_bytes(note.read_bytes() + b"\nmy edit\n")
    assert [p.name for p, _ in undo(world).problems] == [f"{name}.md"]
    key = str((world.vault / other / f"{other}.md").relative_to(world.root))
    assert look(world)[0][key] == before[key]


def test_edited_project_file_does_not_keep_the_others(world):
    world.put(world.desktop, {"LAB4 SWB/LAB4.uvproj": "<P/>", "LAB4 SWB/a.c": "void a(){}",
                              "LAB4 SWB/b.c": "void b(){}"})
    clean(world)
    folder = world.vault / "SWB/Lab 4"
    (folder / "b.c").write_text("edited")
    result = undo(world)
    assert [p.name for p, _ in result.problems] == ["b.c"]
    assert [p.name for p in result.restored] == ["LAB4 SWB"]
    assert not (folder / "a.c").exists() and (folder / "b.c").read_text() == "edited"


# The vault during an unfinished merge

def start_merge(world):
    (world.vault / ".git/MERGE_HEAD").write_text("x")
    return {k: v for k, v in look(world)[0].items() if k.startswith("Notes")}


def vault_now(world):
    return {k: v for k, v in look(world)[0].items() if k.startswith("Notes")}


def test_links_are_not_written_during_a_merge(world, monkeypatch):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    jobs = jobs_for(world)

    def stop(self):
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(cleanup._Runner, "_add_links", stop)
        with pytest.raises(Crash):
            run(world, jobs)
    before = start_merge(world)
    summary = finish_cleanup(world.settings, data_folder(world))
    assert vault_now(world) == before
    assert [p.name for p in summary.missing_links] == ["SO_Lab8.txt"]


def test_merge_that_starts_during_the_cleanup(world, monkeypatch):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    original = cleanup._Runner._add_links

    def merge_first(self):
        start_merge(world)
        return original(self)

    monkeypatch.setattr(cleanup._Runner, "_add_links", merge_first)
    assert clean(world).missing_links


def test_half_done_job_waits_until_the_merge_is_over(world, monkeypatch):
    world.put(world.desktop, {"sprawozdanie_watki.docx": NEW_REPORT})
    jobs, original = jobs_for(world, {"sprawozdanie_watki.docx": "Replace"}), ops.copy

    def stop(*arguments):
        original(*arguments)
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(ops, "copy", stop)
        with pytest.raises(Crash):
            run(world, jobs)
    before = start_merge(world)
    with pytest.raises(Refusal, match="merge"):
        finish_cleanup(world.settings, data_folder(world))
    assert vault_now(world) == before and pending(data_folder(world))
    (world.vault / ".git/MERGE_HEAD").unlink()
    finish_cleanup(world.settings, data_folder(world))
    assert (world.vault / OLD_REPORT).read_bytes() == NEW_REPORT


def test_git_that_can_not_be_asked_is_a_problem(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git/index").write_bytes(b"not an index")
    assert guard.vault_problem(tmp_path)
    monkeypatch.setattr(guard.shutil, "which", lambda name: None)
    assert guard.vault_problem(tmp_path)


# Places

def test_uni_deeper_on_the_desktop_is_refused(world):
    place = world.desktop / "Studia/UNI"
    place.parent.mkdir()
    shutil.move(world.uni, place)
    world.settings.uni = place
    assert any("UNI" in p for p in check_places(world.settings))


def test_uni_written_another_way_is_still_uni(world):
    import _winapi
    alias = world.root / "alias"
    _winapi.CreateJunction(str(world.desktop), str(alias))
    world.settings.uni = alias / "UNI"
    try:
        assert plan_for(world).proposals == []
    finally:
        alias.rmdir()


@pytest.mark.parametrize("place", ["vault", "uni"])
def test_desktop_inside_the_vault_or_uni_is_refused(world, place):
    world.settings.desktop = getattr(world, place) / "SO"
    world.settings.uni = world.uni
    assert check_places(world.settings)


def test_file_is_never_its_own_safe_copy(world):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    jobs = jobs_for(world)
    jobs.jobs[0].needs_copies[0]["paths"] = [str(world.desktop / "semafory.pdf")]
    assert "copy" in left(run(world, jobs))["semafory.pdf"]


def test_missing_drive_of_the_personal_folder(world):
    code = ("from desktop_cleaner.cleanup import free_space; from pathlib import Path\n"
            "try: free_space(Path('Q:/x/y'))\nexcept Exception as e: print(type(e).__name__)")
    result = subprocess.run([sys.executable, "-c", code], timeout=20, capture_output=True, text=True)
    assert result.stdout.strip() == "Refusal"
    world.settings.personal = Path("Q:/From Desktop")
    assert any("Personal" in p for p in check_places(world.settings))


# The second check

@pytest.mark.parametrize("change", ["gone", "edited"])
def test_leftover_answer_depends_on_the_vault_copy_too(world, change):
    text = "Laboratorium 6 WinDLX\nZadanie\nPetla po wektorze DLX dluga"
    copy = world.vault / "AOK/Lab 6 - WinDLX arytmetyka/orig.pdf"
    world.put(world.vault, {"AOK/Lab 6 - WinDLX arytmetyka/orig.pdf": pdf(text, note="1")})
    world.put(world.desktop, {"wydruk.pdf": pdf(text, note="2")})
    plan = plan_for(world)
    copy.unlink() if change == "gone" else copy.write_bytes(b"something else")
    assert "wydruk.pdf" in left(clean(world, plan=plan))


def test_replace_notices_that_the_vault_file_changed(world):
    world.put(world.desktop, {"sprawozdanie_watki.docx": NEW_REPORT})
    plan = plan_for(world)
    (world.vault / OLD_REPORT).write_bytes(b"even newer, from another computer")
    summary = clean(world, {"sprawozdanie_watki.docx": "Replace"}, plan=plan)
    assert "vault" in left(summary)["sprawozdanie_watki.docx"]
    assert (world.vault / OLD_REPORT).read_bytes() == b"even newer, from another computer"


def test_file_to_replace_that_is_gone_does_not_stop_the_rest(world, two_drives):
    world.put(world.desktop, {"sprawozdanie_watki.docx": NEW_REPORT, "IMG_1.jpg": b"1"})
    plan = plan_for(world)
    (world.vault / OLD_REPORT).unlink()
    summary = clean(world, {"sprawozdanie_watki.docx": "Replace"}, plan=plan)
    assert "sprawozdanie_watki.docx" in left(summary)
    assert (world.settings.personal / "IMG_1.jpg").exists()


def test_newest_of_two_files_replaces_the_vault_file(world):
    newest = docx("Sprawozdanie: wątki", "Najnowsze")
    world.put(world.desktop, {"sprawozdanie_watki (1).docx": NEW_REPORT}, age_days=1)
    world.put(world.desktop, {"sprawozdanie_watki.docx": newest})
    summary = clean(world, default="recommended")
    assert (world.vault / OLD_REPORT).read_bytes() == newest
    assert "newer" in left(summary)["sprawozdanie_watki (1).docx"]


# Deciding

def test_several_versions_in_the_vault_are_a_question(world):
    world.put(world.vault, {"SO/Lab 8 - muteksy/raport_muteksy.docx": docx("A stary raport"),
                            "SO/Lab 8 - muteksy/raport_muteksy (1).docx": docx("B stary raport")})
    world.put(world.desktop, {"raport_muteksy.docx": docx("C nowy raport calkiem")})
    proposal, = plan_for(world).proposals
    assert proposal.situation == "S8" and proposal.question
    assert proposal.copies[0].name == "raport_muteksy.docx"


def test_suggested_name_taken_in_the_vault_is_a_question(world):
    taken = "AOK/Lab 6 - WinDLX arytmetyka/Zadanie Lab6.pdf"
    world.put(world.vault, {taken: pdf("Inny tekst zadania w skarbcu, stara wersja")})
    world.put(world.desktop, {"4564564.pdf": pdf(TASK_SHEET)})
    proposal, = plan_for(world).proposals
    assert proposal.situation == "S8" and proposal.copies == [world.vault / taken]


def test_two_uni_folders_for_one_lab_are_a_question(world):
    world.put(world.uni, {"SO/Lab8/x.txt": "1x", "SO/lab8 stare/y.txt": "2y"})
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    proposal, = plan_for(world).proposals
    assert proposal.question
    offered = {o.targets[0].uni.parent.name for o in proposal.options if o.targets[0].uni}
    assert offered == {"Lab8", "lab8 stare"}


def test_two_groups_do_not_claim_the_same_name(world):
    first, second = (f"Laboratorium 6 WinDLX\nZadanie\n{x}" for x in (
        "Petla po wektorze DLX pierwsza", "Inna tresc petli WinDLX druga"))
    world.put(world.desktop, {
        "111.pdf": pdf(first, note="1"), "AOK Lab6 opis.pdf": pdf(first, note="2"),
        "333.pdf": pdf(second, note="3"), "444.pdf": pdf(second, note="4")})
    summary = clean(world, {"111.pdf": "Keep 111.pdf", "333.pdf": "Keep 333.pdf"})
    assert summary.left == []


def test_lock_file_inside_a_folder_is_not_ignored(world):
    world.put(world.desktop, {"stare/~$plan.docx": "unique text"})
    proposal, = plan_for(world).proposals
    assert proposal.question and proposal.only_copies == ["~$plan.docx"]


def test_damaged_lzma_zip_is_a_question(world, monkeypatch):
    import lzma
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_LZMA) as archive:
        archive.writestr("a.txt", "hello " * 500)
    world.put(world.desktop, {"x.zip": data.getvalue()})

    def damaged(*_):
        raise lzma.LZMAError("Corrupt input data")

    monkeypatch.setattr(zipfile.ZipFile, "read", damaged)
    proposal, = plan_for(world).proposals
    assert proposal.question and "damaged" in proposal.reason


# Names

def test_name_with_a_dot_at_the_end_is_another_file(world):
    world.put(world.desktop, {"stare/main1": CODE})
    world.put(world.uni, {"PO/main1": CODE})
    odd = winfs.long(world.desktop / "stare") + "\\main1."
    with open(odd, "wb") as file:
        file.write(b"UNIQUE")
    try:
        proposal, = plan_for(world).proposals
        assert proposal.question and proposal.only_copies == ["main1."]
    finally:
        os.remove(odd)


@pytest.mark.parametrize("drives", ["same drive", "another drive"])
def test_name_that_is_not_valid_unicode(world, monkeypatch, drives):
    if drives == "another drive":
        monkeypatch.setattr(ops, "same_drive", lambda a, b: False)
    name = "zly\ud800.txt"
    (world.desktop / name).write_bytes(b"z")
    try:
        clean(world, {name: "Personal folder"})
        assert (world.settings.personal / name).read_bytes() == b"z"
        assert undo(world).problems == []
        assert (world.desktop / name).read_bytes() == b"z"
    finally:
        # pytest can't delete such names by itself
        for folder, _, files in os.walk(winfs.long(world.root)):
            for file in files:
                if "\ud800" in file:
                    os.remove(os.path.join(folder, file))


def test_short_link_counts_as_a_link(world):
    note = world.vault / "SO/SO.md"
    text = note.read_bytes().decode("utf-8")
    row = next(line for line in text.splitlines() if "Muteksy" in line)
    note.write_bytes(text.replace(row, row.rstrip()[:-1] + " [[raport_muteksy.docx]] |").encode())
    before = note.read_bytes()
    world.put(world.vault, {"SO/Lab 8 - muteksy/raport_muteksy.docx": docx("stary raport tutaj")})
    world.put(world.desktop, {"raport_muteksy.docx": docx("nowy raport tutaj inny")})
    summary = clean(world, {"raport_muteksy.docx": "Replace"})
    assert note.read_bytes() == before and summary.missing_links == []


def test_no_new_scan_while_a_cleanup_is_unfinished(world, monkeypatch, capsys):
    from desktop_cleaner.cli import main

    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    jobs = jobs_for(world)

    def stop(*_):
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(cleanup._Runner, "_attempt", stop)
        with pytest.raises(Crash):
            run(world, jobs)
    settings = world.root / "settings.json"
    world.settings.save(settings)
    assert main(["plan", "--settings", str(settings), "--data", str(data_folder(world))]) == 1
    assert "interrupted" in capsys.readouterr().err


def test_contents_helper_sees_every_file(world):
    assert contents(world.root) == look(world)[1]
