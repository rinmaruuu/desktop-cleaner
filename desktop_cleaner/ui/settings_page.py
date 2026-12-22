from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout,
                               QHeaderView, QLineEdit, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from desktop_cleaner import winfs
from desktop_cleaner.remember import Memory, Rule
from desktop_cleaner.settings import Settings, Subject, check_places, discover_subjects
from desktop_cleaner.ui.style import Label, fixed_label, frame, scroll_page

_COLUMNS = ("Subject", "Folder in the vault", "Folder in UNI", "Other names", "Lab words",
            "Latest labs", "Lab folders in UNI", "Index note")
_ORDERS = {"number": "Highest numbers", "index": "Last in the index"}


class SettingsPage(QWidget):
    saved = Signal(object)
    cancelled = Signal()

    def __init__(self, memory: Memory):
        super().__init__()
        self._memory, self._first = memory, False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        area, body = scroll_page()
        outer.addWidget(area, 1)
        self.title, self._intro = Label("", "title"), Label("", "muted")
        body.addWidget(self.title)
        body.addWidget(self._intro)

        places = QGridLayout()
        places.setHorizontalSpacing(12)
        self.desktop, self.vault, self.uni, self.personal = (QLineEdit() for _ in range(4))
        self.desktop.setEnabled(False)
        for row, (name, edit, note) in enumerate((
                ("Vault", self.vault, "The folder that holds one folder for each subject"),
                ("UNI", self.uni, "Working files for the next classes"),
                ("Personal folder", self.personal, "For files that are not for university"),
                ("Desktop", self.desktop, "Windows says where it is"))):
            label = fixed_label(name, 110)
            edit.setAccessibleName(name)
            places.addWidget(label, row * 2, 0)
            places.addWidget(edit, row * 2, 1)
            if edit is not self.desktop:
                browse = QPushButton("Browse…")
                browse.setAccessibleName(f"Browse for {name}")
                browse.clicked.connect(lambda _=False, e=edit, n=name: self._browse(e, n))
                places.addWidget(browse, row * 2, 2)
            places.addWidget(Label(note, "muted"), row * 2 + 1, 1)
        places.setColumnStretch(1, 1)
        body.addLayout(places)
        self.vault.editingFinished.connect(self._find_subjects)

        self._subjects_title = Label("Subjects", "heading")
        body.addWidget(self._subjects_title)
        self._subjects_note = Label(
            "Fill in only what differs. Separate several names or words with commas.", "muted")
        body.addWidget(self._subjects_note)
        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(_COLUMNS)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setAccessibleName("Subjects")
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(self.table)
        self._table_buttons = QWidget()
        buttons = QHBoxLayout(self._table_buttons)
        buttons.setContentsMargins(0, 0, 0, 0)
        add, remove = QPushButton("Add subject"), QPushButton("Remove selected")
        add.clicked.connect(lambda: self._add_row(Subject("")))
        remove.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()))
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch()
        body.addWidget(self._table_buttons)

        self._answers_title = Label("Remembered answers", "heading")
        body.addWidget(self._answers_title)
        self._answers = QVBoxLayout()
        self._answers.setSpacing(6)
        body.addLayout(self._answers)
        self.delete_buttons: list[QPushButton] = []
        body.addStretch()

        footer = frame("footer")
        bottom = QHBoxLayout(footer)
        bottom.setContentsMargins(24, 12, 24, 12)
        self.problems = Label("", "problem")
        self.cancel_button, self.save_button = QPushButton("Cancel"), QPushButton("Save")
        self.save_button.setObjectName("primary")
        self.cancel_button.clicked.connect(self.cancelled)
        self.save_button.clicked.connect(self._save)
        bottom.addWidget(self.problems, 1)
        bottom.addWidget(self.cancel_button)
        bottom.addWidget(self.save_button)
        outer.addWidget(footer)

    def show_settings(self, settings: Settings | None, problem: str = "") -> None:
        self._first = settings is None
        self.title.setText("Welcome" if self._first else "Settings")
        self._intro.setText(
            "Choose your vault and check the other folders. Nothing on the disk changes until you "
            "have seen a plan and clicked Clean up." if self._first else "")
        self._intro.setVisible(self._first)
        self.cancel_button.setVisible(not self._first)
        self.problems.setText(problem)
        known = settings or Settings(vault="")
        self.vault.setText("" if self._first else str(known.vault))
        self.desktop.setText(str(known.desktop))
        self.uni.setText(str(known.uni))
        self.personal.setText(str(known.personal))
        self._show_subjects(known.subjects)
        self._show_answers()

    def _browse(self, edit: QLineEdit, name: str) -> None:
        folder = QFileDialog.getExistingDirectory(self, f"Choose: {name}", edit.text())
        if folder:
            edit.setText(str(Path(folder)))
            edit.editingFinished.emit()

    # Subjects

    def _find_subjects(self) -> None:
        vault = Path(self.vault.text())
        if self.vault.text() and vault.is_dir() and not self.subjects():
            self._show_subjects(discover_subjects(Settings(vault=vault)))

    def _show_subjects(self, subjects: list[Subject]) -> None:
        self.table.setRowCount(0)
        for widget in (self._subjects_title, self._subjects_note, self.table, self._table_buttons):
            widget.setVisible(bool(subjects) or not self._first)
        for subject in subjects:
            self._add_row(subject)
        self.table.resizeColumnsToContents()
        for column in range(self.table.columnCount()):
            self.table.setColumnWidth(column, min(max(self.table.columnWidth(column), 90), 220))

    def _add_row(self, subject: Subject) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        texts = {0: subject.name, 1: subject.vault, 2: subject.uni, 3: ", ".join(subject.aliases),
                 4: ", ".join(subject.lab_words), 7: subject.index if subject.name else ""}
        for column, text in texts.items():
            self.table.setItem(row, column, QTableWidgetItem(text))
        order = QComboBox()
        for value, text in _ORDERS.items():
            order.addItem(text, value)
        order.setCurrentIndex(order.findData(subject.order))
        self.table.setCellWidget(row, 5, order)
        folders = QCheckBox()
        folders.setChecked(subject.uni_lab_folders)
        folders.setAccessibleName("UNI has a folder for each lab")
        self.table.setCellWidget(row, 6, folders)
        height = self.table.horizontalHeader().sizeHint().height() + 8
        rows = sum(self.table.rowHeight(r) for r in range(self.table.rowCount()))
        scrollbar = self.table.horizontalScrollBar().sizeHint().height()
        self.table.setFixedHeight(height + rows + scrollbar)

    def subjects(self) -> list[Subject]:
        result = []
        for row in range(self.table.rowCount()):
            text = [self.table.item(row, c).text().strip() if self.table.item(row, c) else ""
                    for c in range(len(_COLUMNS))]
            if text[0]:
                result.append(Subject(
                    text[0], text[1], text[2], _split(text[3]), _split(text[4]) or ["Lab"],
                    self.table.cellWidget(row, 5).currentData(),
                    self.table.cellWidget(row, 6).isChecked(), text[7]))
        return result

    # Remembered answers

    def _show_answers(self) -> None:
        while self._answers.count():
            widget = self._answers.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.delete_buttons = []
        self._answers_title.setVisible(not self._first)
        if self._first:
            return
        if not self._memory.rules:
            self._answers.addWidget(Label("None yet.", "muted"))
        for rule in self._memory.rules:
            self._add_answer(rule)

    def _add_answer(self, rule: Rule) -> None:
        line = frame("card")
        row = QHBoxLayout(line)
        row.setContentsMargins(14, 8, 10, 8)
        texts = QVBoxLayout()
        texts.addWidget(Label(f"Files like {rule.example}", "name"))
        about = f", {rule.subject}" if rule.subject else ""
        texts.addWidget(Label(f"Answer: {rule.answer}{about}", "muted"))
        row.addLayout(texts, 1)
        delete = QPushButton("Delete")
        delete.setObjectName("quiet")
        delete.setAccessibleName(f"Delete the answer for files like {rule.example}")
        delete.clicked.connect(lambda: (self._memory.delete(rule), self._show_answers()))
        row.addWidget(delete, 0, Qt.AlignTop)
        self.delete_buttons.append(delete)
        self._answers.addWidget(line)

    # Saving

    def _save(self) -> None:
        if not self.vault.text().strip():
            self.problems.setText("Choose the vault folder first")
            return
        settings = Settings(
            vault=Path(self.vault.text().strip()), desktop=Path(self.desktop.text()),
            uni=self.uni.text().strip() or None, personal=self.personal.text().strip() or None,
            subjects=self.subjects())
        problems = check_places(settings)
        if not problems:
            problems = [f"{s.name}: the vault has no folder {s.vault}" for s in settings.subjects
                        if not Path(winfs.long(settings.vault / s.vault)).is_dir()]
        self.problems.setText("\n".join(problems))
        if not problems:
            self.saved.emit(replace(settings))


def _split(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]
