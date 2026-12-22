from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (QBoxLayout, QCheckBox, QFileDialog, QHBoxLayout, QLineEdit, QMenu,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from desktop_cleaner import winfs
from desktop_cleaner.decide import Option, Target
from desktop_cleaner.review import Card
from desktop_cleaner.settings import Settings
from desktop_cleaner.ui.preview import Preview
from desktop_cleaner.ui.style import Label, chip, fixed_label, frame

_MAX_BUTTONS = 4
_NARROW = 640
LEFTOVERS = "Leftovers"


def short(path: Path, settings: Settings) -> str:
    for label, root in (("Vault", settings.vault), ("UNI", settings.uni),
                        ("Leftovers", settings.leftovers)):
        if winfs.is_inside(path, root):
            inside = str(path.relative_to(root))
            return label if inside == "." else f"{label}: {inside}"
    return str(path)


def places(targets: list[Target], names: list[str], settings: Settings) -> list[str]:
    lines = []
    for name, target in zip(names, targets, strict=True):
        found = [short(p, settings) for p in (target.vault, target.uni, target.personal) if p]
        found += [short(place, settings) for _, place in target.members[:4]]
        if len(target.members) > 4:
            found.append(f"and {len(target.members) - 4} more files to the vault")
        if target.leftover:
            found.append("the original goes to the leftovers" if target.vault else LEFTOVERS)
        if target.replaces:
            found.append("the old version goes to the backup folder")
        if len(names) > 1 and found:
            found = [f"{name} → {place}" for place in found]
        else:
            found = [place[:1].upper() + place[1:] for place in found]
        lines += found
    return lines


class OptionButton(QPushButton):
    def __init__(self, option: Option, lines: list[str], recommended: bool):
        super().__init__()
        self.setObjectName("option")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.label, self.recommended = option.label, recommended
        self.setAccessibleName(option.label + (", recommended" if recommended else ""))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(2)
        top = QHBoxLayout()
        top.addWidget(Label(option.label, "name"), 1)
        if recommended:
            top.addWidget(chip("Recommended", calm=True))
        layout.addLayout(top)
        self._lines = Label("", "muted")
        layout.addWidget(self._lines)
        self.show_lines(lines)
        for label in self.findChildren(QWidget):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
        policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def show_lines(self, lines: list[str]) -> None:
        self._lines.setText("\n".join(lines))
        self._lines.setVisible(bool(lines))
        self.setAccessibleDescription(". ".join(lines))

    # A button measures only its own text, not the layout inside.
    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self.layout().totalHeightForWidth(width)

    def sizeHint(self) -> QSize:
        return self.layout().totalSizeHint()

    def minimumSizeHint(self) -> QSize:
        return self.layout().totalMinimumSize()


def _menu_text(text: str) -> str:
    return text.replace("&", "&&")


class _Answering:
    """What a question card and a row of a certain proposal have in common."""

    card: Card
    settings: Settings

    def other_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder", str(self.settings.vault))
        if not folder:
            return
        self.refused = self.card.send_to(Path(folder))
        self.refresh()
        self.changed.emit()

    def _choose(self, number: int) -> None:
        self.refused = ""
        self.card.choose(number)
        self.refresh()
        self.changed.emit()

    def _rename(self, text: str) -> None:
        self.refused = ""
        self.card.rename(text)
        self.changed.emit()

    def show_problem(self, text: str) -> None:
        text = self.refused or text
        self.problem.setText(text)
        self.problem.setVisible(bool(text))


def _name_edit(what: str) -> QLineEdit:
    edit = QLineEdit()
    edit.setAccessibleName(what)
    return edit


class QuestionCard(_Answering, QWidget):
    changed = Signal()

    def __init__(self, card: Card, settings: Settings):
        super().__init__()
        self.card, self.settings, self.refused = card, settings, ""
        proposal = card.proposal
        self.setMinimumWidth(300)       # else the wide layout would never let the card get narrow
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._frame = frame("card")
        outer.addWidget(self._frame)
        self._columns = QBoxLayout(QBoxLayout.LeftToRight, self._frame)
        self._columns.setContentsMargins(16, 16, 16, 14)
        self._columns.setSpacing(18)
        self.preview = Preview(proposal.items)
        self._columns.addWidget(self.preview, 0, Qt.AlignTop)
        body = QVBoxLayout()
        body.setSpacing(8)
        self._columns.addLayout(body, 1)

        top = QHBoxLayout()
        top.addWidget(Label(", ".join(i.name for i in proposal.items), "heading"), 1)
        if proposal.label:
            top.addWidget(chip(proposal.label), 0, Qt.AlignTop)
        body.addLayout(top)
        body.addWidget(Label(proposal.reason, "muted"))
        if proposal.only_copies:
            names = proposal.only_copies
            more = f" and {len(names) - 6} more" if len(names) > 6 else ""
            body.addWidget(Label(f"Only here: {', '.join(names[:6])}{more}", "muted"))

        self._options = QVBoxLayout()
        self._options.setSpacing(6)
        body.addLayout(self._options)
        self.option_buttons: list[OptionButton] = []

        self.name_label, self.name_edit = fixed_label("Name", 80), _name_edit("New name of the file")
        self.folder_label = fixed_label("New folder", 80)
        self.folder_edit = _name_edit("New folder in the vault")
        for label, edit in ((self.name_label, self.name_edit), (self.folder_label, self.folder_edit)):
            row = QHBoxLayout()
            row.addWidget(label)
            row.addWidget(edit, 1)
            body.addLayout(row)
        self.name_edit.textEdited.connect(self._rename)
        self.folder_edit.textEdited.connect(self._rename_folder)
        self.problem = Label("", "problem")
        body.addWidget(self.problem)

        bottom = QHBoxLayout()
        self.remember = QCheckBox("Do this for similar files next time")
        self.remember.toggled.connect(lambda on: setattr(card, "remember", on))
        self.more_button = QPushButton("More…")
        self.more_button.setObjectName("quiet")
        self.more_button.clicked.connect(lambda: self.menu().popup(
            self.more_button.mapToGlobal(self.more_button.rect().bottomLeft())))
        self.skip_button = QPushButton("Skip")
        self.skip_button.setObjectName("quiet")
        self.skip_button.setCheckable(True)
        self.skip_button.setToolTip("Leave it on the Desktop for now")
        self.skip_button.clicked.connect(self._skip)
        bottom.addWidget(self.remember)
        bottom.addStretch()
        bottom.addWidget(self.more_button)
        bottom.addWidget(self.skip_button)
        body.addLayout(bottom)
        body.addStretch()
        self.refresh()

    def _visible_options(self) -> list[int]:
        numbers = list(range(min(len(self.card.options), _MAX_BUTTONS)))
        for wanted in (self.card.recommended, self.card.chosen):
            if wanted is not None and wanted not in numbers:
                # The chosen one must be visible, the recommended one must stay visible.
                keep = {self.card.recommended, wanted}
                numbers.remove(next(n for n in reversed(numbers) if n not in keep))
                numbers.append(wanted)
        return numbers

    def menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        for number, option in enumerate(self.card.options):
            if number not in self._visible_options():
                menu.addAction(_menu_text(option.label), lambda n=number: self._choose(n))
        if len(self.card.proposal.items) == 1:
            menu.addAction("Other folder…", self.other_folder)
        return menu

    def refresh(self) -> None:
        shown = [(n, self.card.options[n].label) for n in self._visible_options()]
        if shown != getattr(self, "_shown", None):
            self._shown = shown
            self._fill_options()
        for (number, _), button in zip(shown, self.option_buttons, strict=True):
            button.setChecked(number == self.card.chosen)
            button.show_lines(self._lines(number))
        self.skip_button.setChecked(self.card.skipped)
        self.skip_button.setText("Skipped" if self.card.skipped else "Skip")
        self.more_button.setVisible(
            len(self.card.options) > len(shown) or len(self.card.proposal.items) == 1)
        self.remember.setEnabled(self.card.can_remember)
        for label, edit, wanted, text in (
                (self.name_label, self.name_edit, self.card.can_rename,
                 self.card.name if self.card.can_rename else ""),
                (self.folder_label, self.folder_edit, self.card.creates_folder,
                 self.card.folder_name)):
            label.setVisible(wanted)
            edit.setVisible(wanted)
            if edit.text() != text:         # setting it would move the cursor
                edit.setText(text)
        self._frame.setProperty("answered", "true" if self.card.answered else "false")
        self._frame.style().unpolish(self._frame)
        self._frame.style().polish(self._frame)

    def _lines(self, number: int) -> list[str]:
        names = [i.name for i in self.card.proposal.items]
        lines = places(self.card.targets_of(number), names, self.settings)
        if lines == [LEFTOVERS]:
            return [f"Moved to {self.settings.leftovers.name} on the Desktop, not deleted"]
        return lines

    def _fill_options(self) -> None:
        for button in self.option_buttons:
            self._options.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.option_buttons = []
        for number, _ in self._shown:
            button = OptionButton(self.card.options[number], self._lines(number),
                                  number == self.card.recommended)
            button.clicked.connect(lambda _=False, n=number: self._choose(n))
            self._options.addWidget(button)
            self.option_buttons.append(button)

    def _choose(self, number: int) -> None:
        super()._choose(number)
        kept = [n for n, t in enumerate(self.card.options[number].targets) if t.vault or t.uni]
        if len(kept) == 1 and len(self.card.proposal.items) > 1:
            self.preview.show_item(kept[0])

    def _skip(self) -> None:
        self.refused = ""
        if self.card.skipped:
            self.card.restore()
        else:
            self.card.skip()
        self.refresh()
        self.changed.emit()

    def _rename_folder(self, text: str) -> None:
        self.card.rename_folder(text)
        self.changed.emit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        narrow = self.width() < _NARROW
        self._columns.setDirection(QBoxLayout.BottomToTop if narrow else QBoxLayout.LeftToRight)


class Row(_Answering, QWidget):
    """A certain proposal: can be excluded, renamed and sent somewhere else."""

    changed = Signal()

    def __init__(self, card: Card, settings: Settings):
        super().__init__()
        self.card, self.settings, self.refused = card, settings, ""
        self.group = card.group
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 9, 10, 9)
        layout.setSpacing(10)
        names = ", ".join(i.name for i in card.proposal.items)
        self.include = QCheckBox()
        self.include.setChecked(True)
        self.include.setAccessibleName(f"Include {names}")
        self.include.toggled.connect(self._include)
        layout.addWidget(self.include, 0, Qt.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        layout.addLayout(texts, 1)
        top = QHBoxLayout()
        top.addWidget(Label(names, "name"), 1)
        if card.remembered:
            top.addWidget(chip("Remembered answer", calm=True), 0, Qt.AlignTop)
        if card.proposal.label:
            top.addWidget(chip(card.proposal.label, calm=True), 0, Qt.AlignTop)
        texts.addLayout(top)
        texts.addWidget(Label(card.proposal.reason, "muted"))
        self._places = Label("", "muted")
        texts.addWidget(self._places)
        self.name_edit = _name_edit("New name of the file")
        self.name_edit.hide()
        self.name_edit.textEdited.connect(self._rename)
        texts.addWidget(self.name_edit)
        self.problem = Label("", "problem")
        self.problem.hide()
        texts.addWidget(self.problem)
        self.change_button = QPushButton("Change…")
        self.change_button.setObjectName("quiet")
        self.change_button.setAccessibleName(f"Change where {names} goes")
        self.change_button.clicked.connect(lambda: self.menu().popup(
            self.change_button.mapToGlobal(self.change_button.rect().bottomLeft())))
        layout.addWidget(self.change_button, 0, Qt.AlignTop)
        self.refresh()

    def menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        for number, option in enumerate(self.card.options):
            action = menu.addAction(_menu_text(option.label), lambda n=number: self._choose(n))
            action.setCheckable(True)
            action.setChecked(number == self.card.chosen)
        menu.addSeparator()
        if len(self.card.proposal.items) == 1:
            menu.addAction("Other folder…", self.other_folder)
        if self.card.can_rename:
            menu.addAction("Rename…", self._start_renaming)
        return menu

    def _start_renaming(self) -> None:
        self.name_edit.setText(self.card.name)
        self.name_edit.show()
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def _include(self, on: bool) -> None:
        if on:
            self.card.restore()
        else:
            self.card.skip()
        self.refresh()
        self.changed.emit()

    def refresh(self) -> None:
        included = self.card.chosen is not None
        self.change_button.setEnabled(included)
        self.name_edit.setEnabled(included)
        if included:
            self.group = self.card.group
            names = [i.name for i in self.card.proposal.items]
            lines = places(self.card.targets, names, self.settings)
            # The leftovers group already says where its files go.
            self._places.setText("\n".join(f"→ {line}" for line in lines if line != LEFTOVERS))
            self._places.setVisible(any(line != LEFTOVERS for line in lines))
        else:
            self._places.setText("Stays on the Desktop")
            self._places.show()
        if not self.card.can_rename:
            self.name_edit.hide()
