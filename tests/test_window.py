"""Drives the real window with mouse clicks, always on a temporary copy."""

import os
import time
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from desktop_cleaner import cleanup, ops, plan, recycle
from desktop_cleaner.cleanup import pending
from desktop_cleaner.recycle import Bin
from desktop_cleaner.settings import Settings
from desktop_cleaner.ui import style
from desktop_cleaner.ui.app import OnlyCopy
from desktop_cleaner.ui.window import Window
from tests.cleaning import data_folder, look
from tests.documents import docx
from tests.world import SEMAPHORES


@pytest.fixture(scope="session")
def app():
    created = QApplication.instance() or QApplication([])
    style.apply(created)
    return created


@pytest.fixture
def world(world):
    return world.with_archive()


@pytest.fixture
def open_window(app, world):
    windows = []

    def create(save=True):
        if save:
            world.settings.save(data_folder(world) / "settings.json")
        window = Window(data_folder(world))
        windows.append(window)
        window.resize(1000, 760)
        window.show()
        return window

    yield create
    for window in windows:
        wait(lambda window=window: not window.busy)
        window.close()
        window.deleteLater()
    app.processEvents()


def pause(seconds=0.005):
    """QTest.qWait would hold the interpreter lock and starve the work beside the window."""
    end = time.monotonic() + seconds
    while True:
        QApplication.processEvents()
        time.sleep(0.002)
        if time.monotonic() >= end:
            return


def wait(condition, seconds=20):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "waited too long"
        pause()


def click(button):
    assert button.isEnabled(), f"{button.text()} is disabled"
    QTest.mouseClick(button, Qt.LeftButton)


def scan(window):
    click(window.start.scan_button)
    wait(lambda: not window.busy)
    return window.review


def card_for(review, name):
    return next(c for c in [*review.question_cards, *review.rows]
                if name in [i.name for i in c.card.proposal.items])


def answer(card, label):
    click(next(b for b in card.option_buttons if b.label == label))


def clean(window):
    click(window.review.clean_button)
    wait(lambda: not window.busy)
    return window.done


def shown_text(widget):
    texts = [label.text() for label in widget.findChildren(QLabel) if label.isVisibleTo(widget)]
    return "\n".join(texts).replace("\u200b", "")


# Start and settings

def test_first_start_asks_for_the_vault_and_proposes_the_rest(world, open_window, monkeypatch):
    monkeypatch.setattr("desktop_cleaner.winfs.desktop_folder", lambda: world.desktop)
    window = open_window(save=False)
    page = window.settings_page
    assert window.page is page and page.vault.text() == ""
    assert page.uni.text() == str(world.uni)
    assert page.personal.text().endswith("From Desktop")
    page.personal.setText(str(world.settings.personal))
    click(page.save_button)
    assert "vault" in page.problems.text().lower() and window.page is page
    page.vault.setText(str(world.vault))
    page.vault.editingFinished.emit()
    assert "SO" in [s.name for s in page.subjects()]
    click(page.save_button)
    assert window.page is window.start
    saved = Settings.load(data_folder(world) / "settings.json")
    assert saved.vault == world.vault and {"AOK", "SO", "PO"} <= {s.name for s in saved.subjects}


def test_window_is_empty_before_the_first_scan(world, open_window):
    world.put(world.desktop, {"IMG_1.jpg": b"1!"})
    window = open_window()
    assert window.page is window.start
    assert "IMG_1" not in shown_text(window)
    assert window.review.question_cards == [] and window.review.rows == []


def test_settings_keep_the_subjects(world, open_window):
    window = open_window()
    click(window.settings_button)
    page = window.settings_page
    assert page.subjects() == world.settings.subjects
    click(page.save_button)
    assert Settings.load(data_folder(world) / "settings.json") == world.settings


def test_settings_can_be_cancelled(world, open_window):
    window = open_window()
    click(window.settings_button)
    window.settings_page.personal.setText("Q:/other")
    click(window.settings_page.cancel_button)
    assert window.page is window.start
    click(window.settings_button)
    assert window.settings_page.personal.text() == str(world.settings.personal)


def test_damaged_settings_are_reported_and_kept(world, open_window):
    data_folder(world).mkdir(parents=True)
    (data_folder(world) / "settings.json").write_text("{broken")
    window = open_window(save=False)
    page = window.settings_page
    assert window.page is page and "settings" in page.problems.text()
    page.vault.setText(str(world.vault))
    page.uni.setText(str(world.uni))
    page.personal.setText(str(world.settings.personal))
    click(page.save_button)
    assert (data_folder(world) / "settings.broken.json").read_text() == "{broken"


def test_missing_place_is_an_error_before_the_scan(world, open_window):
    window = open_window()
    world.vault.rename(world.vault.with_name("moved"))
    scan(window)
    assert window.page is window.start
    assert "Vault" in window.start.message.text()


def test_window_answers_during_a_slow_scan(world, open_window, monkeypatch):
    world.put(world.desktop, {"IMG_1.jpg": b"1!"})
    original = plan.scan_desktop

    def slow(*arguments):
        time.sleep(0.6)
        return original(*arguments)

    monkeypatch.setattr(plan, "scan_desktop", slow)
    window = open_window()
    click(window.start.scan_button)
    longest, last = 0.0, time.monotonic()
    while window.busy:
        pause()
        longest, last = max(longest, time.monotonic() - last), time.monotonic()
        assert window.page in (window.work, window.review)
    assert longest < 0.3 and window.page is window.review


def test_window_can_be_closed_during_a_scan(world, open_window, monkeypatch):
    for number in range(30):
        world.put(world.desktop, {f"IMG_{number}.jpg": str(number) * 3})
    window = open_window()
    click(window.start.scan_button)
    window.close()
    assert not window.isVisible()
    wait(lambda: not window.busy)


def test_tidy_desktop(world, open_window):
    window = open_window()
    scan(window)
    assert window.page is window.start and "tidy" in window.start.message.text()


def test_only_one_copy_runs(app, tmp_path):
    first, shown = OnlyCopy(tmp_path), []
    assert first.start(lambda: shown.append(1))
    second = OnlyCopy(tmp_path)
    assert not second.start(lambda: None)
    wait(lambda: shown == [1])
    first.stop()
    third = OnlyCopy(tmp_path)
    assert third.start(lambda: None)
    third.stop()


# Review

def test_ordinary_day_takes_two_clicks(world, open_window):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES, "SO_Lab8.txt": "so"})
    window = open_window()
    review = scan(window)
    assert window.page is review and review.question_cards == []
    done = clean(window)
    assert window.page is done
    assert sorted(os.listdir(world.desktop)) == ["UNI", "_do_usuniecia"]
    text = shown_text(done)
    assert "semafory.pdf" in text and "SO_Lab8.txt" in text


def test_clean_up_is_disabled_until_all_questions_are_answered(world, open_window):
    world.put(world.desktop, {"IMG_1.jpg": b"1!", "IMG_2.jpg": b"2!"})
    window = open_window()
    review = scan(window)
    assert not review.clean_button.isEnabled() and "2 questions" in review.status.text()
    answer(card_for(review, "IMG_1.jpg"), "Personal folder")
    assert not review.clean_button.isEnabled() and "1 question " in review.status.text() + " "
    click(card_for(review, "IMG_2.jpg").skip_button)
    assert review.clean_button.isEnabled()
    done = clean(window)
    assert (world.settings.personal / "IMG_1.jpg").exists()
    assert (world.desktop / "IMG_2.jpg").exists() and "skipped it" in shown_text(done)


def test_card_shows_the_reason_the_label_and_a_recommendation(world, open_window):
    world.put(world.desktop, {"wakacje/a.jpg": b"a!", "wakacje/b.jpg": b"b!"})
    card = card_for(scan(open_window()), "wakacje")
    text = shown_text(card)
    assert "Only copy" in text and "a.jpg" in text and "exist nowhere else" in text
    assert 2 <= len(card.option_buttons) <= 4
    assert [b.recommended for b in card.option_buttons].count(True) == 1


KINDS = {
    "S5": {"LAB4 SWB/LAB4.uvproj": "<P/>", "LAB4 SWB/main.c": "void nowe() {}"},
    "S6": {"wakacje/a.jpg": b"a!"},
    "S8": {"sprawozdanie_watki.docx": docx("Sprawozdanie: wątki", "Nowe")},
    "S11": {"SO_Lab10_kolejki.txt": "a!"},
    "S12": {"IMG_1.jpg": b"1!"},
    "S13": {"zepsute.zip": b"not a zip"},
}


@pytest.mark.parametrize("situation", KINDS)
def test_every_kind_of_question_can_be_answered(world, open_window, situation):
    world.put(world.desktop, KINDS[situation])
    window = open_window()
    card, = scan(window).question_cards
    assert card.card.proposal.situation == situation
    assert 2 <= len(card.option_buttons) <= 4
    best = next(b for b in card.option_buttons if b.recommended)
    click(best)
    assert best.isChecked() and window.review.clean_button.isEnabled() == (
        card.card.group != "Desktop")


def test_group_of_documents(world, open_window):
    world.with_desktop()
    card = card_for(scan(open_window()), "Lab6.1.pdf")
    assert card.card.proposal.situation == "S9"
    click(next(b for b in card.option_buttons if b.recommended))
    assert card.name_edit.isVisible() and card.name_edit.text() == "Zadanie Lab6.pdf"
    before = card.preview.shown_name
    click(card.preview.next_button)
    assert card.preview.shown_name != before


def test_previews(world, open_window):
    from PySide6.QtGui import QImage
    picture = QImage(60, 40, QImage.Format_RGB32)
    picture.fill(Qt.red)
    picture.save(str(world.desktop / "IMG_1.png"))
    world.put(world.desktop, {
        "lista.txt": "chleb\nmleko", "przepis.docx": docx("Ciasto z jabłkami", "Upiecz"),
        "wakacje/a.jpg": b"a!"})
    from tests.documents import pdf
    world.put(world.desktop, {"ulotka.pdf": pdf("Ulotka")})
    review = scan(open_window())
    wait(lambda: all(c.preview.loaded for c in review.question_cards))
    assert card_for(review, "IMG_1.png").preview.has_image
    assert card_for(review, "ulotka.pdf").preview.has_image
    assert "chleb" in card_for(review, "lista.txt").preview.text
    assert "jabłkami" in card_for(review, "przepis.docx").preview.text
    assert "a.jpg" in card_for(review, "wakacje").preview.text


def test_preview_does_not_hold_the_file(world, open_window):
    from tests.documents import pdf
    world.put(world.desktop, {"ulotka.pdf": pdf("Ulotka")})
    window = open_window()
    card, = scan(window).question_cards
    answer(card, "Personal folder")
    assert "ulotka.pdf" in shown_text(clean(window))
    assert (world.settings.personal / "ulotka.pdf").exists()


def test_certain_file_can_be_excluded(world, open_window):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES, "SO_Lab8.txt": "so"})
    window = open_window()
    row = card_for(scan(window), "semafory.pdf")
    row.include.setChecked(False)
    clean(window)
    assert (world.desktop / "semafory.pdf").exists() and not (world.desktop / "SO_Lab8.txt").exists()


def test_destination_of_a_certain_file_can_be_changed(world, open_window):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    window = open_window()
    review = scan(window)
    row, = review.rows
    assert review.shown_groups() == ["Vault + UNI"]
    next(a for a in row.menu().actions() if a.text() == "Personal folder").trigger()
    assert review.shown_groups() == ["Personal folder"]
    row.include.setChecked(False)
    assert not review.clean_button.isEnabled()
    row.include.setChecked(True)
    clean(window)
    assert (world.settings.personal / "SO_Lab8.txt").exists()


def test_other_folder(world, open_window, monkeypatch):
    world.put(world.desktop, {"IMG_1.jpg": b"1!"})
    window = open_window()
    card, = scan(window).question_cards
    folders = [world.root, world.uni / "SO"]
    monkeypatch.setattr("desktop_cleaner.ui.cards.QFileDialog.getExistingDirectory",
                        lambda *_: str(folders.pop(0)))
    card.other_folder()
    assert "Choose a folder" in card.problem.text() and not window.review.clean_button.isEnabled()
    card.other_folder()
    assert next(b for b in card.option_buttons if b.isChecked()).label == "Other folder: SO"
    clean(window)
    assert (world.uni / "SO/IMG_1.jpg").exists()


def test_name_is_checked_while_typing(world, open_window):
    world.put(world.desktop, {"IMG_1.jpg": b"1!"})
    window = open_window()
    card, = scan(window).question_cards
    answer(card, "Personal folder")
    card.name_edit.setFocus()
    card.name_edit.selectAll()
    QTest.keyClicks(card.name_edit, "a?.jpg")
    assert "character" in card.problem.text() and not window.review.clean_button.isEnabled()
    card.name_edit.selectAll()
    QTest.keyClicks(card.name_edit, "rower.jpg")
    assert card.problem.isHidden() and window.review.clean_button.isEnabled()
    clean(window)
    assert (world.settings.personal / "rower.jpg").exists()


def test_answer_is_remembered_and_can_be_deleted_in_settings(world, open_window):
    world.put(world.desktop, {"IMG_1.jpg": b"1!"})
    window = open_window()
    card, = scan(window).question_cards
    answer(card, "Personal folder")
    click(card.remember)
    done = clean(window)
    world.put(world.desktop, {"IMG_2.jpg": b"2!"})
    click(done.again_button)
    wait(lambda: not window.busy)
    row, = window.review.rows
    assert "Remembered" in shown_text(row)
    click(window.review.cancel_button)
    click(window.settings_button)
    button, = window.settings_page.delete_buttons
    click(button)
    click(window.settings_page.save_button)
    assert len(scan(window).question_cards) == 1


def test_file_names_are_not_read_as_markup(world, open_window):
    world.put(world.desktop, {"raport &b #1;.jpg": b"1!"})
    card, = scan(open_window()).question_cards
    assert "raport &b #1;.jpg" in shown_text(card)
    assert all(label.textFormat() == Qt.PlainText for label in card.findChildren(QLabel))


# Done

@pytest.fixture
def bin_folder(tmp_path, monkeypatch):
    import shutil
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setattr(recycle, "send2trash", lambda path: shutil.move(path, folder))
    monkeypatch.setattr(recycle, "bin_for", lambda path: Bin(10**9, 0))
    return folder


def test_main_test_case_in_the_window(world, open_window):
    before = look(world.with_desktop())[0]
    window = open_window()
    review = scan(window)
    for card in review.question_cards:
        click(next(b for b in card.option_buttons if b.recommended))
    done = clean(window)
    assert window.page is done and look(world)[0] != before
    click(done.undo_button)
    wait(lambda: not window.busy)
    assert look(world)[0] == before
    assert "Undone" in done.title.text() and not done.undo_button.isVisible()


def test_undo_that_has_problems_can_be_repeated(world, open_window):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    window = open_window()
    scan(window)
    done = clean(window)
    world.put(world.desktop, {"semafory.pdf": b"another"})
    click(done.undo_button)
    wait(lambda: not window.busy)
    assert "another file" in shown_text(done) and done.undo_button.isVisible()
    (world.desktop / "semafory.pdf").unlink()
    click(done.undo_button)
    wait(lambda: not window.busy)
    assert (world.desktop / "semafory.pdf").read_bytes() == SEMAPHORES


def test_leftovers_go_to_the_bin_only_after_confirmation(world, open_window, bin_folder):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    window = open_window()
    scan(window)
    done = clean(window)
    click(done.send_button)
    assert done.confirm.isVisible() and os.listdir(bin_folder) == []
    text = shown_text(done.confirm)
    assert "Undo" in text and "1 item" in text
    click(done.confirm_no)
    assert not done.confirm.isVisible() and os.listdir(bin_folder) == []
    click(done.send_button)
    click(done.confirm_yes)
    wait(lambda: not window.busy)
    assert os.listdir(bin_folder) == ["semafory.pdf"]
    assert not done.send_button.isEnabled() and "Recycle Bin" in done.message.text()


def test_obsidian_reminder_stays_after_the_bin(world, open_window, bin_folder, monkeypatch):
    monkeypatch.setattr(cleanup.winfs, "is_running", lambda name: False)
    world.put(world.desktop, {"SO_Lab8.txt": "so", "semafory.pdf": SEMAPHORES})
    window = open_window()
    scan(window)
    done = clean(window)
    click(done.send_button)
    click(done.confirm_yes)
    wait(lambda: not window.busy)
    assert "Recycle Bin" in done.message.text() and "Open Obsidian" in done.message.text()


def test_refusal_of_the_bin_is_shown(world, open_window, bin_folder, monkeypatch):
    monkeypatch.setattr(recycle, "bin_for", lambda path: Bin(1, 0))
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    window = open_window()
    scan(window)
    done = clean(window)
    click(done.send_button)
    click(done.confirm_yes)
    wait(lambda: not window.busy)
    assert "too big" in done.message.text() and (world.settings.leftovers / "semafory.pdf").exists()


def test_open_leftovers(world, open_window, monkeypatch):
    opened = []
    monkeypatch.setattr("desktop_cleaner.ui.window.QDesktopServices.openUrl", opened.append)
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    window = open_window()
    scan(window)
    click(clean(window).open_button)
    assert Path(opened[0].toLocalFile()) == world.settings.leftovers


def test_links_and_the_obsidian_reminder(world, open_window, monkeypatch):
    monkeypatch.setattr(cleanup.winfs, "is_running", lambda name: False)
    world.put(world.desktop, {"SO_Lab8.txt": "so", "PO lab5 opis.docx": docx("nowy opis sklepu")})
    window = open_window()
    for card in scan(window).question_cards:
        click(next(b for b in card.option_buttons if b.recommended))
    text = shown_text(clean(window))
    assert "Open Obsidian" in text
    assert "SO.md" in text and "PO lab5 opis.docx" in text and "no link" in text.lower()


def test_cleanup_that_can_not_start_is_explained(world, open_window, monkeypatch):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})      # needs room for the copies
    window = open_window()
    review = scan(window)
    monkeypatch.setattr(cleanup, "free_space", lambda path: 1)
    clean(window)
    assert window.page is review and "space" in review.message.text()
    monkeypatch.undo()


# After a crash

class Crash(Exception):
    pass


@pytest.mark.parametrize("ending", ["finish", "undo"])
def test_interrupted_cleanup_is_settled_first(world, open_window, monkeypatch, ending):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES, "SO_Lab8.txt": "so"})
    before = look(world)[0]
    window = open_window()
    scan(window)
    steps = [0]

    def crash():
        steps[0] += 1
        if steps[0] > 6:
            raise Crash("the power went")

    with monkeypatch.context() as patch:
        patch.setattr(ops, "checkpoint", crash)
        clean(window)
    assert pending(data_folder(world))
    window = open_window()
    start = window.start
    assert start.recovery.isVisible() and not start.scan_button.isVisible()
    click(start.finish_button if ending == "finish" else start.undo_button)
    wait(lambda: not window.busy)
    assert window.page is window.done and pending(data_folder(world)) is None
    if ending == "undo":
        assert look(world)[0] == before
    else:
        assert sorted(os.listdir(world.desktop)) == ["UNI", "_do_usuniecia"]


def test_settings_wait_until_the_interrupted_cleanup_is_settled(world, open_window, monkeypatch):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    window = open_window()
    scan(window)

    def crash():
        raise Crash("the power went")

    with monkeypatch.context() as patch:
        patch.setattr(ops, "checkpoint", crash)
        clean(window)
    window = open_window()
    assert window.start.recovery.isVisible() and not window.settings_button.isVisible()
    click(window.start.undo_button)
    wait(lambda: not window.busy)
    assert window.settings_button.isVisible()


def test_settings_that_can_not_be_saved(world, open_window, monkeypatch):
    window = open_window()
    click(window.settings_button)

    def refuse(self, file):
        raise PermissionError("no access")

    monkeypatch.setattr(Settings, "save", refuse)
    click(window.settings_page.save_button)
    assert window.page is window.settings_page and "no access" in window.settings_page.problems.text()


def test_answers_that_can_not_be_saved_stop_the_cleanup(world, open_window, monkeypatch):
    world.put(world.desktop, {"IMG_1.jpg": b"1!"})
    window = open_window()
    card, = scan(window).question_cards
    answer(card, "Personal folder")
    click(card.remember)

    def refuse(self):
        raise PermissionError("no access")

    monkeypatch.setattr("desktop_cleaner.remember.Memory._save", refuse)
    clean(window)
    assert window.page is window.review and "no access" in window.review.message.text()
    assert (world.desktop / "IMG_1.jpg").exists()


def test_last_cleanup_can_be_undone_after_a_restart(world, open_window):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    window = open_window()
    assert not window.start.undo_last_button.isVisible()
    scan(window)
    clean(window)
    window = open_window()
    click(window.start.undo_last_button)
    wait(lambda: not window.busy)
    assert (world.desktop / "semafory.pdf").exists()


def test_window_waits_for_the_cleanup_before_closing(world, open_window, monkeypatch):
    world.put(world.desktop, {"semafory.pdf": SEMAPHORES})
    window = open_window()
    scan(window)
    original = ops.move

    def slow(*arguments):
        time.sleep(0.4)
        original(*arguments)

    monkeypatch.setattr(ops, "move", slow)
    click(window.review.clean_button)
    window.close()
    assert window.isVisible() and "close" in shown_text(window.work)
    wait(lambda: not window.isVisible())
    assert (world.settings.leftovers / "semafory.pdf").exists()


@pytest.mark.parametrize("size", [(980, 760), (560, 460)])
def test_no_empty_space_inside_cards(world, open_window, size):
    world.with_desktop()
    window = open_window()
    review = scan(window)
    window.resize(*size)
    pause(0.05)
    for card in review.question_cards:
        lowest = max(part.mapTo(card, part.rect().bottomLeft()).y()
                     for part in card.findChildren(QWidget)
                     if part.isVisible() and not part.findChildren(QWidget))
        assert card.height() - lowest < 60


def test_small_window_shows_the_answers_before_the_preview(world, open_window):
    world.put(world.desktop, {"IMG_1.jpg": b"1!"})
    window = open_window()
    card, = scan(window).question_cards

    def top(part):
        return part.mapTo(card, part.rect().topLeft()).y()

    assert top(card.preview) < top(card.option_buttons[0])
    window.resize(560, 460)
    pause(0.05)
    assert top(card.preview) > top(card.skip_button)


def test_settings_texts_are_not_cut_off(world, open_window):
    window = open_window()
    click(window.settings_button)
    window.resize(560, 460)
    pause(0.05)
    page = window.settings_page
    edits = [page.vault, page.uni, page.personal, page.desktop]
    for label in page.findChildren(QLabel):
        if label.isVisible() and label.parent() is page.vault.parent():
            assert not any(label.geometry().intersects(edit.geometry()) for edit in edits), label.text()


def test_subjects_appear_after_the_vault_is_chosen(world, open_window):
    page = open_window(save=False).settings_page
    assert not page.table.isVisible()
    page.vault.setText(str(world.vault))
    page.vault.editingFinished.emit()
    assert page.table.isVisible()


def test_places_of_a_group_name_the_file_on_every_line(world, open_window):
    world.with_desktop()
    card = card_for(scan(open_window()), "Lab6.1.pdf")
    lines = shown_text(card.option_buttons[0]).split("\n")[1:]
    assert sum("→ UNI: " in line for line in lines) == 1
    assert all("→" in line for line in lines if line != "Recommended")


def test_everything_fits_in_a_small_window(world, open_window):
    world.with_desktop()
    window = open_window()
    review = scan(window)
    window.resize(window.minimumSize())
    pause(0.05)
    area = review.scroll
    assert area.horizontalScrollBar().maximum() == 0
    for card in [*review.question_cards, *review.rows]:
        assert card.width() <= area.viewport().width()
        for part in card.findChildren(QWidget):
            if part.isVisible():
                right = part.mapTo(card, part.rect().bottomRight())
                assert right.x() <= card.width() and right.y() <= card.height(), part
        for label in card.findChildren(QLabel):
            if label.isVisible() and label.wordWrap() and label.objectName() != "preview":
                assert label.height() >= label.heightForWidth(label.width()), label.text()


# What the window says is what happens

def test_edited_names_are_shown(world, open_window):
    world.put(world.desktop, {"SO_Lab8.txt": "so", "SO_Lab10_kolejki.txt": "a!"})
    window = open_window()
    review = scan(window)
    row, = review.rows
    row._start_renaming()
    row.name_edit.selectAll()
    QTest.keyClicks(row.name_edit, "opis.txt")
    assert "opis.txt" in shown_text(row) and "→ Vault: SO\\Lab 8 - muteksy\\SO_Lab8.txt" not in shown_text(row)
    card, = review.question_cards
    answer(card, "Create the folder")
    card.folder_edit.selectAll()
    QTest.keyClicks(card.folder_edit, "Lab 10 - IPC")
    card.name_edit.selectAll()
    QTest.keyClicks(card.name_edit, "ipc.txt")
    chosen = next(b for b in card.option_buttons if b.isChecked())
    assert "Lab 10 - IPC\\ipc.txt" in shown_text(chosen)
    clean(window)
    assert (world.vault / "SO/Lab 10 - IPC/ipc.txt").exists()
    assert (world.vault / "SO/Lab 8 - muteksy/opis.txt").exists()


def test_obsidian_reminder_comes_before_the_cleanup(world, open_window, monkeypatch):
    world.put(world.desktop, {"SO_Lab8.txt": "so"})
    window = open_window()
    monkeypatch.setattr(cleanup.winfs, "is_running", lambda name: False)
    assert "Obsidian is not running" in shown_text(scan(window))
    click(window.review.cancel_button)
    monkeypatch.setattr(cleanup.winfs, "is_running", lambda name: True)
    assert "Obsidian" not in shown_text(scan(window))


def test_folder_name_is_shared_by_all_cards_of_a_lab(world, open_window):
    world.put(world.desktop, {"SO_Lab10 projekt/a.uvproj": "<P/>",
                              "SO_Lab10 projekt/main.c": "int nowe10;", "SO_Lab10_x.txt": "a!"})
    first, second = scan(open_window()).question_cards
    for card in (first, second):
        click(card.option_buttons[0])
    first.folder_edit.selectAll()
    QTest.keyClicks(first.folder_edit, "Lab 10 - IPC")
    assert second.folder_edit.text() == "Lab 10 - IPC" and "Lab 10 - IPC" in shown_text(second)
