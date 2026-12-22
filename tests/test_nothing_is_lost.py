"""The whole way from scan to undo, on the main test case and on random Desktops."""

import hashlib
import os
import random

import pytest

from desktop_cleaner import ops
from desktop_cleaner.cleanup import build_jobs, run_cleanup, undo_last
from tests.cleaning import Choice, clean, contents, data_folder, owner_files, plan_for
from tests.documents import archive, docx, pdf
from tests.world import CODE, OLD_CODE, PO_TASK, SEMAPHORES


def names(folder):
    return sorted(os.listdir(folder)) if folder.exists() else []


def test_main_test_case(world):
    world.with_archive().with_desktop()
    before, protected = contents(world.root), (world.desktop / "desktop.ini").read_bytes()
    old_report = (world.vault / "SO/Lab 6 - wątki/sprawozdanie_watki.docx").read_bytes()
    new_report = (world.desktop / "sprawozdanie_watki.docx").read_bytes()
    summary = clean(world, {"PO_lab5.zip": "Leftover", "Zad1": "Leftover"})
    vault, uni = world.vault, world.uni

    for name, lab, uni_lab in [
        ("AOK_Lab6_GROUP_00_sprawozdanie.pdf", "AOK/Lab 6 - WinDLX arytmetyka", "AOK/LAB6"),
        ("Etapy potoku.pdf", "AOK/Materiały", "AOK/LAB6"),
        ("Zadanie Lab6.pdf", "AOK/Lab 6 - WinDLX arytmetyka", "AOK/LAB6"),
        ("sprawozdanie_muteksy.docx", "SO/Lab 8 - muteksy", "SO/Lab8"),
    ]:
        assert (vault / lab / name).read_bytes() == (uni / uni_lab / name).read_bytes()
    assert (vault / "SO/Lab 6 - wątki/sprawozdanie_watki.docx").read_bytes() == new_report
    assert old_report in [p.read_bytes() for p in data_folder(world).rglob("*.docx")]

    leftovers = names(world.settings.leftovers)
    assert {"semafory.pdf", "PO lab5 zad1 v3.docx", "main1.cpp", "main1.exe", "PO_lab5.zip", "Zad1",
            "ExampleBrowserSetup-1.0.exe"} <= set(leftovers)
    assert len({"Lab6.1.pdf", "4564564.pdf", "lab6.pdf"} & set(leftovers)) == 2
    assert [n for n in names(world.desktop) if not n.endswith(".lnk")] == [
        "UNI", "_do_usuniecia", "desktop.ini"]
    assert (world.desktop / "desktop.ini").read_bytes() == protected
    assert before <= contents(world.root)
    assert vault / "AOK/Materiały/Etapy potoku.pdf" not in summary.missing_links
    assert {n.name for n in summary.linked} == {"AOK.md", "SO.md"}


def random_desktop(random_: random.Random) -> dict:
    def new(kind):
        return f"{kind} {random_.random()}"

    makers = [
        lambda: (f"SO_Lab{random_.randint(5, 11)}_{random_.randint(1, 9)}.txt", new("text")),
        lambda: (f"sprawozdanie_{random_.choice(['watki', 'muteksy', 'sieci'])}.docx",
                 docx("Sprawozdanie: wątki", new("raport"))),
        lambda: (f"{random_.randint(100, 999)}.pdf", pdf(
            "Laboratorium 6 WinDLX\nZadanie\nPetla po wektorze DLX", note=random_.choice("123"))),
        lambda: (f"kopia {random_.randint(1, 5)}.pdf", SEMAPHORES),
        lambda: (f"PO lab5 {random_.randint(1, 5)}.docx", PO_TASK),
        lambda: (f"PO_lab5_{random_.randint(1, 5)}.cpp", random_.choice(
            [CODE, OLD_CODE, CODE.replace("\n", "\r\n"), new("int")])),
        lambda: (f"IMG_{random_.randint(1, 99)}.jpg", new("photo")),
        lambda: (f"Setup-{random_.randint(1, 9)}.exe", new("MZ")),
        lambda: (f"arch{random_.randint(1, 5)}.zip", archive(
            {"a.cpp": random_.choice([CODE, new("int")]), "ż/b.txt": new("b")})),
        lambda: (f"Zad{random_.randint(1, 3)}/main.cpp", random_.choice([CODE, new("int")])),
        lambda: (f"Zad{random_.randint(1, 3)}/obrazy/ł.png", new("png")),
        lambda: (f"LAB{random_.randint(3, 6)} SWB/LAB.uvproj", "<P/>"),
        lambda: (f"LAB{random_.randint(3, 6)} SWB/main.c", new("void")),
        lambda: ("~$raport.docx", "lock"),
        lambda: ("pusty.txt", ""),
        lambda: ("skrót.lnk", "link"),
    ]
    return dict(random_.choice(makers)() for _ in range(random_.randint(3, 16)))


def disturb(world, random_):
    """What may happen between the scan and the click on Clean up."""
    files = [p for base in (world.desktop, world.vault) for p in base.rglob("*")
             if p.is_file() and ".git" not in p.parts]
    for path in random_.sample(files, min(3, len(files))):
        what = random_.choice(["edit", "delete", "rename", "add"])
        if what == "edit":
            path.write_bytes(path.read_bytes() + b" edited")
        elif what == "delete":
            path.unlink()
        elif what == "rename":
            path.rename(path.with_name("nowa " + path.name))
        else:
            path.with_name("dodany.txt").write_text(f"added {random_.random()}")


@pytest.mark.parametrize("seed", range(60))
def test_random_desktop(world, seed, monkeypatch):
    random_ = random.Random(seed)
    world.with_archive()
    world.put(world.desktop, random_desktop(random_))
    if seed % 2:
        monkeypatch.setattr(ops, "same_drive", lambda a, b: False)
    plan = plan_for(world)
    choices = [Choice(p, random_.choice([None, p.recommended, *range(len(p.options))]))
               if p.question else Choice(p, p.recommended) for p in plan.proposals]
    jobs = build_jobs(plan, choices, world.settings)
    if seed % 3 == 0:
        disturb(world, random_)
    if seed % 4 == 0:
        original = ops.move

        def unreliable(source, target, *rest):
            if random_.random() < 0.2:
                raise OSError(5, "Input/output error")
            original(source, target, *rest)

        monkeypatch.setattr(ops, "move", unreliable)

    before, files = owner_files(world), contents(world.root)
    # Protected entries are not mentioned at all.
    protected = {n for n in os.listdir(world.desktop) if n == "UNI" or n.startswith("~$")
                 or n.endswith(".lnk")}
    originals = set(os.listdir(world.desktop)) - protected
    summary = run_cleanup(jobs, world.settings, data_folder(world))

    after = owner_files(world)
    assert files <= contents(world.root)
    moved, left = {m.path.name for m in summary.moved}, {p.name for p, _ in summary.left}
    assert not moved & left and originals <= moved | left | {"dodany.txt"} | {
        n for n in originals if n.startswith("nowa ")}
    assert protected <= set(os.listdir(world.desktop))
    for name in left & originals:
        assert (world.desktop / name).exists(), f"{name} was reported as left alone"
    replaced = {str(p.relative_to(world.root)) for c in choices if c.option is not None
                for t in c.proposal.options[c.option].targets for p in [t.replaces] if p}
    for path, state in before.items():
        if path.startswith("Notes") and path not in replaced and not path.endswith(".md") \
                and state is not None:
            assert after[path] == state, f"{path} in the vault was changed"

    assert_leftovers_have_copies(world, jobs, summary)

    if seed % 4 == 0:
        monkeypatch.setattr(ops, "move", original)
    result = undo_last(world.settings, data_folder(world)) if jobs.jobs else None
    assert not result or result.problems == []
    assert owner_files(world) == before
    assert files <= contents(world.root)
    assert not list(world.root.rglob("~dc-*"))


def assert_leftovers_have_copies(world, jobs, summary):
    safe = contents(world.vault) | contents(world.uni)
    text = {p.read_bytes().replace(b"\r\n", b"\n") for base in (world.vault, world.uni)
            for p in base.rglob("*") if p.is_file()}
    moved = {m.path: m.places[0] for m in summary.moved}
    for job in jobs.jobs:
        place = next((v for k, v in moved.items() if str(k) == job.path), None)
        if job.needs_copies is None or place is None or place.suffix == ".zip":
            continue
        for path in [place] if place.is_file() else [p for p in place.rglob("*") if p.is_file()]:
            data = path.read_bytes()
            assert {_sha(data)} <= safe or data.replace(b"\r\n", b"\n") in text, path


def _sha(data):
    return hashlib.sha256(data).hexdigest()
