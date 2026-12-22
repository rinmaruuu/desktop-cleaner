"""Walks through the real window on made-up files and saves a picture of every step.

Run: .venv\\Scripts\\python -m tests.walk_window [folder for the pictures] [normal|small]
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"       # the look the owner gets, not the test one

from PySide6.QtCore import Qt                                       # noqa: E402
from PySide6.QtTest import QTest                                    # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea             # noqa: E402

from desktop_cleaner import ops, recycle                            # noqa: E402
from desktop_cleaner.recycle import Bin                             # noqa: E402
from desktop_cleaner.ui import style                                # noqa: E402
from desktop_cleaner.ui.window import Window                        # noqa: E402
from tests.cleaning import data_folder, look                        # noqa: E402
from tests.test_window import pause                                 # noqa: E402
from tests.world import World                                       # noqa: E402

SIZES = {"normal": (980, 760), "small": (560, 460)}


class Walk:
    def __init__(self, folder: Path, root: Path, size: str):
        self.folder, self.size, self.number = folder, size, 0
        self.world = World(root).with_archive().with_desktop()
        self.data = data_folder(self.world)

    def open(self) -> Window:
        window = Window(self.data)
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.resize(*SIZES[self.size])
        window.show()
        return window

    def click(self, window: Window, button) -> None:
        assert button.isEnabled() and button.isVisible(), button.text()
        QTest.mouseClick(button, Qt.LeftButton)
        while window.busy:
            pause(0.01)

    def picture(self, window: Window, name: str, pages: int = 9) -> None:
        """One picture for every screenful."""
        pause(0.12)
        self.number += 1
        area = window.page.findChild(QScrollArea)
        bar = area.verticalScrollBar() if area else None
        for page in range(pages):
            if bar:
                bar.setValue(page * bar.pageStep())
                pause(0.03)
            window.grab().save(str(
                self.folder / f"{self.size}-{self.number:02}-{name}-{page + 1}.png"))
            if not bar or bar.value() == bar.maximum():
                break
        if bar:
            bar.setValue(0)

    def run(self) -> None:
        window = self.open()
        page = window.settings_page
        page.uni.setText(str(self.world.uni))
        page.desktop.setText(str(self.world.desktop))
        page.personal.setText(str(self.world.settings.personal))
        self.picture(window, "first-start")
        page.vault.setText(str(self.world.vault))
        page.vault.editingFinished.emit()
        self.picture(window, "first-start-filled")
        window.close()
        self.world.settings.save(self.data / "settings.json")

        before = look(self.world)[0]
        window = self.open()
        self.picture(window, "start")
        QTest.mouseClick(window.start.scan_button, Qt.LeftButton)
        self.picture(window, "scanning")
        while window.busy:
            pause(0.01)
        review = window.review
        while not all(c.preview.loaded for c in review.question_cards):
            pause(0.01)
        self.picture(window, "questions")
        for card in review.question_cards:
            self.click(window, next(b for b in card.option_buttons if b.recommended))
        review.rows[0].include.setChecked(False)
        named = next(c for c in review.question_cards if c.name_edit.isVisible())
        named.name_edit.setFocus()
        named.name_edit.selectAll()
        QTest.keyClicks(named.name_edit, "zadanie?.pdf")
        self.picture(window, "answered-bad-name")
        named.name_edit.selectAll()
        QTest.keyClicks(named.name_edit, "Zadanie Lab6.pdf")
        next(c for c in review.question_cards if c.remember.isEnabled()).remember.click()
        self.click(window, review.clean_button)
        done = window.done
        self.picture(window, "done")
        self.click(window, done.undo_button)
        self.picture(window, "undone")
        assert look(self.world)[0] == before, "undo did not restore the start state"

        self.click(window, done.again_button)
        for card in window.review.question_cards:
            self.click(window, next(b for b in card.option_buttons if b.recommended))
        self.click(window, window.review.clean_button)
        self.click(window, done.send_button)
        self.picture(window, "recycle-bin-question", pages=1)
        self.click(window, done.confirm_yes)
        self.picture(window, "recycle-bin-sent", pages=1)
        window.close()
        window = self.open()
        self.click(window, window.settings_button)
        self.picture(window, "settings")
        window.close()
        self.interrupted()

    def interrupted(self) -> None:
        self.world.put(self.world.desktop, {"SO_Lab8 a.txt": "a!", "SO_Lab8 b.txt": "b!"})
        window, original, steps = self.open(), ops.checkpoint, [0]
        self.click(window, window.start.scan_button)
        for card in window.review.question_cards:
            self.click(window, next(b for b in card.option_buttons if b.recommended))

        def crash():
            steps[0] += 1
            if steps[0] > 6:
                raise RuntimeError("the power went")

        ops.checkpoint = crash
        try:
            self.click(window, window.review.clean_button)
        finally:
            ops.checkpoint = original
        window.close()
        window = self.open()
        self.picture(window, "interrupted")
        self.click(window, window.start.finish_button)
        self.picture(window, "finished", pages=1)
        window.close()


def main() -> None:
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else "screenshots").resolve()
    folder.mkdir(exist_ok=True)
    app = QApplication([])
    style.apply(app)
    for size in sys.argv[2:] or SIZES:
        for old in folder.glob(f"{size}-*.png"):
            old.unlink()
        with tempfile.TemporaryDirectory(prefix="dc_walk_") as root:
            root = Path(root)
            (root / "bin").mkdir()
            recycle.send2trash = lambda path, root=root: shutil.move(path, root / "bin")
            recycle.bin_for = lambda path: Bin(10**9, 0)
            Walk(folder, root / "home", size).run()
    print(f"{len(list(folder.glob('*.png')))} pictures in {folder}")


if __name__ == "__main__":
    main()
