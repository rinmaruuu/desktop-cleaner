import os
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QHBoxLayout, QMainWindow, QProgressBar, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from desktop_cleaner import cleanup, winfs
from desktop_cleaner.cleanup import Refusal, Summary, UndoSummary
from desktop_cleaner.desktop import Skipped
from desktop_cleaner.hashing import Cache
from desktop_cleaner.journal import JournalError
from desktop_cleaner.plan import PlacesError, make_plan
from desktop_cleaner.recycle import SendSummary, send_leftovers
from desktop_cleaner.remember import Memory
from desktop_cleaner.review import GROUPS, Review
from desktop_cleaner.settings import Settings
from desktop_cleaner.ui.cards import QuestionCard, Row, short
from desktop_cleaner.ui.preview import stop_loading
from desktop_cleaner.ui.settings_page import SettingsPage
from desktop_cleaner.ui.style import Label, frame, scroll_page
from desktop_cleaner.ui.work import Work

_GROUP_NAMES = {"Personal": "Personal folder", "Desktop": "Stays on the Desktop"}


def _button(text: str, kind: str = "") -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(kind)
    return button


def _count(number: int, thing: str) -> str:
    return f"{number} {thing}" + ("" if number == 1 else "s")


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()


class _Message(Label):
    """A notice on a coloured background, hidden while it is empty."""

    def __init__(self):
        super().__init__("", "banner")
        self.setMargin(10)
        self.hide()

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setVisible(bool(text))


class StartPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self.setAttribute(Qt.WA_StyledBackground)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        self.message = _Message()
        outer.addWidget(self.message)
        outer.addStretch(2)
        self.scan_button = _button("Scan", "big")
        outer.addWidget(self.scan_button, 0, Qt.AlignHCenter)
        self.hint = Label("Looks at the Desktop and proposes a plan. Nothing is moved yet.", "muted")
        self.hint.setAlignment(Qt.AlignHCenter)
        outer.addSpacing(10)
        outer.addWidget(self.hint)

        self.recovery = frame("card")
        self.recovery.setMaximumWidth(560)
        box = QVBoxLayout(self.recovery)
        box.setContentsMargins(20, 18, 20, 18)
        box.setSpacing(12)
        self.recovery_title = Label("", "heading")
        box.addWidget(self.recovery_title)
        self.recovery_text = Label("", "muted")
        box.addWidget(self.recovery_text)
        row = QHBoxLayout()
        self.finish_button = _button("Finish the cleanup", "primary")
        self.undo_button = _button("Undo it")
        row.addWidget(self.finish_button)
        row.addWidget(self.undo_button)
        row.addStretch()
        box.addLayout(row)
        center = QHBoxLayout()
        center.addStretch(1)
        center.addWidget(self.recovery, 20)
        center.addStretch(1)
        outer.addLayout(center)
        outer.addStretch(3)
        self.undo_last_button = _button("", "quiet")
        outer.addWidget(self.undo_last_button, 0, Qt.AlignHCenter)

    def refresh(self, data: Path) -> None:
        problem, journal, last = "", None, None
        try:
            journal, last = cleanup.pending(data), cleanup.undoable(data)
        except (JournalError, OSError) as error:
            problem = str(error)
        undoing = journal is not None and bool(journal.marks.get("undoing"))
        self.recovery.setVisible(journal is not None)
        self.recovery_title.setText("The last undo was interrupted" if undoing
                                    else "The last cleanup was interrupted")
        self.recovery_text.setText(
            "Some files are not back in their places yet." if undoing else
            "Some files were moved and some were not. Nothing is lost: finish the cleanup, or put "
            "everything back.")
        self.finish_button.setVisible(not undoing)
        self.undo_button.setText("Finish the undo" if undoing else "Undo it")
        self.scan_button.setVisible(journal is None and not problem)
        self.hint.setVisible(journal is None and not problem)
        self.undo_last_button.setVisible(last is not None and journal is None)
        if last:
            self.undo_last_button.setText(
                f"Undo the cleanup of {last.astimezone().strftime('%d.%m.%Y, %H:%M')}")
        if problem:
            self.message.setText(problem)


class WorkPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        self.setAttribute(Qt.WA_StyledBackground)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(40, 24, 40, 24)
        outer.addStretch(2)
        self.title, self.current, self.note = Label("", "title"), Label("", "muted"), Label("")
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        for widget in (self.title, bar, self.current, self.note):
            outer.addWidget(widget)
            outer.addSpacing(8)
        outer.addStretch(3)

    def begin(self, title: str) -> None:
        self.title.setText(title)
        self.current.setText("")
        self.note.setText("")


class ReviewPage(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.review: Review | None = None
        self.settings: Settings | None = None
        self.question_cards: list[QuestionCard] = []
        self.rows: list[Row] = []
        self._groups: dict[str, tuple[QWidget, Label, QVBoxLayout]] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.scroll, self._body = scroll_page()
        outer.addWidget(self.scroll, 1)
        footer = frame("footer")
        bottom = QHBoxLayout(footer)
        bottom.setContentsMargins(24, 12, 24, 12)
        bottom.setSpacing(10)
        self.status = Label("")
        self.cancel_button = _button("Cancel")
        self.clean_button = _button("Clean up", "primary")
        bottom.addWidget(self.status, 1)
        bottom.addWidget(self.cancel_button)
        bottom.addWidget(self.clean_button)
        outer.addWidget(footer)
        self.message = _Message()

    def show_review(self, review: Review, settings: Settings) -> None:
        self.clear()
        self.review, self.settings = review, settings
        self.message = _Message()
        self._body.addWidget(self.message)
        reminder = _Message()
        self._body.addWidget(reminder)
        if review.may_write_vault and not winfs.is_running("Obsidian.exe"):
            reminder.setText("Obsidian is not running. Open it, so that the vault is synced.")
        if review.questions:
            self._body.addWidget(Label("Questions", "title"))
        for card in review.questions:
            widget = QuestionCard(card, settings)
            self.question_cards.append(widget)
            self._body.addWidget(widget)
        if review.ready:
            self._body.addSpacing(6)
            self._body.addWidget(Label("Ready to go", "title"))
        for name in GROUPS:
            section = QWidget()
            layout = QVBoxLayout(section)
            layout.setContentsMargins(0, 0, 0, 6)
            layout.setSpacing(6)
            heading = Label("", "heading")
            layout.addWidget(heading)
            box = frame("card")
            rows = QVBoxLayout(box)
            rows.setContentsMargins(0, 4, 0, 4)
            rows.setSpacing(0)
            layout.addWidget(box)
            self._groups[name] = (section, heading, rows)
            self._body.addWidget(section)
        for card in review.ready:
            row = Row(card, settings)
            self.rows.append(row)
        self._add_notes(review)
        self._body.addStretch()
        for widget in (*self.question_cards, *self.rows):
            widget.changed.connect(self.refresh)
        self.refresh()
        self.scroll.verticalScrollBar().setValue(0)

    def _add_notes(self, review: Review) -> None:
        for title, lines in (
                ("Left alone", [f"{s.path.name}: {s.reason}" for s in review.plan.skipped]),
                ("Could not be read in the vault or UNI", [
                    short(p, self.settings) for p in review.plan.unreadable])):
            if lines:
                self._body.addWidget(Label(title, "heading"))
                self._body.addWidget(Label("\n".join(lines), "muted"))

    def clear(self) -> None:
        for row in self.rows:
            row.setParent(None)
            row.deleteLater()
        self.question_cards, self.rows, self._groups, self.review = [], [], {}, None
        _clear(self._body)

    def shown_groups(self) -> list[str]:
        return [_GROUP_NAMES.get(name, name) for name, (section, _, _) in self._groups.items()
                if not section.isHidden()]

    def refresh(self) -> None:
        # One answer can change another card: a lab folder has one name for all its files.
        for widget in (*self.question_cards, *self.rows):
            widget.refresh()
        for name, (section, heading, rows) in self._groups.items():
            wanted = [row for row in self.rows if row.group == name]
            for position, row in enumerate(wanted):
                if rows.indexOf(row) != position:
                    rows.insertWidget(position, row)
                    row.show()
            section.setVisible(bool(wanted))
            heading.setText(f"{_GROUP_NAMES.get(name, name)} ({len(wanted)})")
        blocked = 0
        for widget in (*self.question_cards, *self.rows):
            problem = self.review.problem(widget.card)
            widget.show_problem(problem or self.review.note(widget.card))
            blocked += bool(problem)
        moving = self.review.moving
        left = self.review.unanswered
        self.status.setText(
            f"{_count(left, 'question')} left. Answer or skip to continue." if left else
            f"{_count(blocked, 'name')} to correct." if blocked else
            f"{_count(moving, 'item')} will be tidied." if moving else "Nothing to tidy.")
        self.clean_button.setEnabled(self.review.can_clean)
        self.changed.emit()


class DonePage(QWidget):
    def __init__(self):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        area, body = scroll_page()
        outer.addWidget(area, 1)
        self.title, self.message = Label("", "title"), _Message()
        body.addWidget(self.title)
        body.addWidget(self.message)
        self._body = QVBoxLayout()
        self._body.setSpacing(10)
        body.addLayout(self._body)
        body.addStretch()

        self.confirm = frame("banner")
        question = QVBoxLayout(self.confirm)
        question.setContentsMargins(16, 12, 16, 12)
        self._question = Label("")
        question.addWidget(self._question)
        row = QHBoxLayout()
        self.confirm_yes = _button("Send to Recycle Bin", "primary")
        self.confirm_no = _button("Keep them")
        row.addStretch()
        row.addWidget(self.confirm_no)
        row.addWidget(self.confirm_yes)
        question.addLayout(row)
        self.confirm_no.clicked.connect(self.confirm.hide)
        holder = QVBoxLayout()
        holder.setContentsMargins(24, 0, 24, 12)
        holder.addWidget(self.confirm)
        outer.addLayout(holder)

        footer = frame("footer")
        bottom = QHBoxLayout(footer)
        bottom.setContentsMargins(24, 12, 24, 12)
        bottom.setSpacing(10)
        self.undo_button = _button("Undo")
        self.open_button = _button("Open leftovers")
        self.send_button = _button("Send leftovers to Recycle Bin")
        self.again_button = _button("New scan", "primary")
        bottom.addWidget(self.undo_button)
        bottom.addWidget(self.open_button)
        bottom.addWidget(self.send_button)
        bottom.addStretch()
        bottom.addWidget(self.again_button)
        outer.addWidget(footer)

    def _begin(self, title: str, message: str, settings: Settings, data: Path) -> None:
        _clear(self._body)
        self._notice = message
        self.title.setText(title)
        self.message.setText(message)
        self.refresh_buttons(settings, data)

    def refresh_buttons(self, settings: Settings, data: Path) -> None:
        self.confirm.hide()
        count = _entries(settings.leftovers)
        self.open_button.setEnabled(bool(count))
        self.send_button.setEnabled(bool(count))
        self.undo_button.setVisible(cleanup.undoable(data) is not None)

    def ask(self, settings: Settings) -> None:
        self._question.setText(
            f"Send everything in {settings.leftovers.name} "
            f"({_count(_entries(settings.leftovers), 'item')}) to the Recycle Bin? "
            "After that, Undo in this app can't bring these files back. You can still restore them "
            "from the Recycle Bin until it is emptied.")
        self.confirm.show()

    def show_summary(self, summary: Summary, settings: Settings, data: Path) -> None:
        reminder = ("Open Obsidian so that the new files in the vault are synced."
                    if summary.open_obsidian else "")
        self._begin("Done" if summary.moved else "Nothing was moved", reminder, settings, data)
        kept = [m for m in summary.moved if not m.leftover or len(m.places) > 1]
        leftovers = [m for m in summary.moved if m.leftover and len(m.places) == 1]
        self._section("Moved", [(m.path.name, "\n".join(
            f"→ {short(p, settings)}" for p in m.places)) for m in kept])
        self._section("Leftovers", [(m.path.name, "") for m in leftovers])
        self._section("Left on the Desktop", [
            (p.name, reason[:1].upper() + reason[1:]) for p, reason in summary.left])
        self._section("Linked in the index notes", [
            (p.name, "The previous version is in the backup folder") for p in summary.linked])
        self._section("No link in the index note", [
            (p.name, f"{short(p, settings)}. Add the link by hand if you want one.")
            for p in summary.missing_links])

    def show_undo(self, summary: UndoSummary, settings: Settings, data: Path) -> None:
        self._begin("Undone, with exceptions" if summary.problems else "Undone",
                    "Settle what is listed below and click Undo again, or leave it as it is."
                    if summary.problems and cleanup.undoable(data) else "", settings, data)
        self._section("Not as it was before", [(p.name, why) for p, why in summary.problems])
        self._section("Back on the Desktop", [(p.name, "") for p in summary.restored])

    def show_sent(self, sent: SendSummary, settings: Settings, data: Path) -> None:
        left = "".join(f"\n{path.name}: {reason}" for path, reason in sent.left)
        self.refresh_buttons(settings, data)
        self.message.setText(f"{_count(len(sent.sent), 'item')} sent to the Recycle Bin."
                             + (f" Not sent:{left}" if left else "")
                             + (f"\n{self._notice}" if self._notice else ""))

    def _section(self, title: str, lines: list[tuple[str, str]]) -> None:
        if not lines:
            return
        self._body.addWidget(Label(f"{title} ({len(lines)})", "heading"))
        box = frame("card")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(3)
        for number, (name, more) in enumerate(lines):
            if number and more:
                layout.addSpacing(6)
            layout.addWidget(Label(name, "name"))
            if more:
                layout.addWidget(Label(more, "muted"))
        self._body.addWidget(box)


def _entries(folder: Path) -> int:
    try:
        return len(os.listdir(winfs.long(folder)))
    except OSError:
        return 0


class Window(QMainWindow):
    def __init__(self, data: Path):
        super().__init__()
        self.setWindowTitle("Desktop Cleaner")
        self.setMinimumSize(560, 460)
        self.resize(980, 760)
        self._data, self._settings_file = data, data / "settings.json"
        self._memory = Memory(data / "answers.json")
        self._settings: Settings | None = None
        self._work: Work | None = None
        self._broken_settings = self._close_later = False

        center = QWidget()
        self.setCentralWidget(center)
        outer = QVBoxLayout(center)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        bar = frame("bar")
        bar.setFixedHeight(48)
        top = QHBoxLayout(bar)
        top.setContentsMargins(24, 0, 16, 0)
        top.addWidget(Label("Desktop Cleaner", "heading"), 1)
        self.settings_button = _button("Settings", "quiet")
        top.addWidget(self.settings_button)
        outer.addWidget(bar)
        self._pages = QStackedWidget()
        outer.addWidget(self._pages, 1)
        self.start, self.work, self.review, self.done = (
            StartPage(), WorkPage(), ReviewPage(), DonePage())
        self.settings_page = SettingsPage(self._memory)
        for page in (self.start, self.work, self.review, self.done, self.settings_page):
            self._pages.addWidget(page)

        self.settings_button.clicked.connect(self._open_settings)
        self.settings_page.saved.connect(self._save_settings)
        self.settings_page.cancelled.connect(self._show_start)
        self.start.scan_button.clicked.connect(self._scan)
        self.start.finish_button.clicked.connect(self._finish)
        self.start.undo_button.clicked.connect(self._undo)
        self.start.undo_last_button.clicked.connect(self._undo)
        self.review.cancel_button.clicked.connect(self._show_start)
        self.review.clean_button.clicked.connect(self._clean)
        self.done.undo_button.clicked.connect(self._undo)
        self.done.again_button.clicked.connect(self._scan)
        self.done.open_button.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self._settings.leftovers))))
        self.done.send_button.clicked.connect(lambda: self.done.ask(self._settings))
        self.done.confirm_yes.clicked.connect(self._send_leftovers)
        self._load_settings()

    @property
    def page(self) -> QWidget:
        return self._pages.currentWidget()

    @property
    def busy(self) -> bool:
        return self._work is not None

    def _show(self, page: QWidget) -> None:
        if page is not self.review and page is not self.work:
            stop_loading()
            self.review.clear()
        self._pages.setCurrentWidget(page)
        # An interrupted cleanup is settled with the places it was started with.
        self.settings_button.setVisible(
            page is self.done or page is self.start and self.start.recovery.isHidden())

    def _show_start(self, message: str = "") -> None:
        self.start.message.setText(message if isinstance(message, str) else "")
        self.start.refresh(self._data)
        self._show(self.start)

    # Settings

    def _load_settings(self) -> None:
        try:
            self._settings = Settings.load(self._settings_file)
        except FileNotFoundError:
            self.settings_page.show_settings(None)
            self._show(self.settings_page)
        except (OSError, ValueError, TypeError, KeyError) as error:
            self._broken_settings = True
            self.settings_page.show_settings(None, f"Can't read the settings: {error}")
            self._show(self.settings_page)
        else:
            self._show_start()

    def _open_settings(self) -> None:
        self.settings_page.show_settings(self._settings)
        self._show(self.settings_page)

    def _save_settings(self, settings: Settings) -> None:
        try:
            if self._broken_settings:
                os.replace(self._settings_file, self._settings_file.with_suffix(".broken.json"))
                self._broken_settings = False
            settings.save(self._settings_file)
        except OSError as error:
            self.settings_page.problems.setText(f"Can't save the settings: {error}")
            return
        self._settings = settings
        self._show_start()

    # Work

    def _run(self, title: str, job: Callable, done: Callable, failed: Callable | None = None,
             can_stop: bool = False) -> None:
        self.work.begin(title)
        self._show(self.work)
        self._work = Work(job, can_stop)
        self._work.progressed.connect(self.work.current.setText)
        self._work.succeeded.connect(lambda result: self._finished(lambda: done(result)))
        self._work.failed.connect(lambda error: self._finished(
            lambda: (failed or self._show_start)(_explain(error))))
        self._work.finished.connect(self._ended)
        self._work.start()

    def _finished(self, show: Callable[[], None]) -> None:
        self._work.wait()
        self._work = None
        show()
        if self._close_later:
            self.close()

    def _ended(self) -> None:
        if self._work and self._work.isFinished():      # stopped: there is no result to show
            self._work = None

    def _scan(self) -> None:
        settings, data = self._settings, self._data

        def job(report):
            with Cache(data / "cache.db") as cache:
                return make_plan(settings, cache, lambda step, path: report(f"{step}: {path.name}"))

        self._run("Scanning…", job, self._show_plan, can_stop=True)

    def _show_plan(self, plan) -> None:
        if not plan.proposals:
            self._show_start("\n".join(["The Desktop is already tidy.", *_left_alone(plan.skipped)]))
            return
        self.review.show_review(Review(plan, self._settings, self._memory), self._settings)
        self._show(self.review)

    def _clean(self) -> None:
        review, settings, data = self.review.review, self._settings, self._data
        stop_loading()

        def job(report):
            jobs = cleanup.build_jobs(review.plan, review.choices(), settings)
            review.save_answers()
            return cleanup.run_cleanup(jobs, settings, data, lambda path: report(path.name))

        self._run("Cleaning up…", job, self._show_summary, self._cleanup_failed)

    def _cleanup_failed(self, message: str) -> None:
        if cleanup.pending(self._data):
            self._show_start(message)
            return
        self.review.message.setText(message)        # nothing has started, so the plan still holds
        self.review.scroll.verticalScrollBar().setValue(0)
        self._show(self.review)

    def _show_summary(self, summary: Summary) -> None:
        self.done.show_summary(summary, self._settings, self._data)
        self._show(self.done)

    def _finish(self) -> None:
        settings, data = self._settings, self._data
        self._run("Finishing the cleanup…", lambda report: cleanup.finish_cleanup(
            settings, data, lambda path: report(path.name)), self._show_summary)

    def _undo(self) -> None:
        settings, data = self._settings, self._data
        self._run("Putting everything back…", lambda report: cleanup.undo_last(settings, data),
                  self._show_undo)

    def _show_undo(self, summary: UndoSummary) -> None:
        self.done.show_undo(summary, self._settings, self._data)
        self._show(self.done)

    def _send_leftovers(self) -> None:
        settings, data = self._settings, self._data
        self._run("Sending the leftovers to the Recycle Bin…",
                  lambda report: send_leftovers(settings, data), self._show_sent, self._not_sent)

    def _show_sent(self, sent: SendSummary) -> None:
        self.done.show_sent(sent, self._settings, self._data)
        self._show(self.done)

    def _not_sent(self, message: str) -> None:
        self.done.refresh_buttons(self._settings, self._data)
        self.done.message.setText(message)
        self._show(self.done)

    def bring_to_front(self) -> None:
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:
        if self._work is None:
            stop_loading()
            event.accept()
        elif self._work.can_stop:
            self._work.stop()
            self._work.wait()
            self._work = None
            event.accept()
        else:
            self._close_later = True
            self.work.note.setText("The window will close when this is done.")
            event.ignore()


def _left_alone(skipped: list[Skipped]) -> list[str]:
    return [f"Left alone: {s.path.name} {s.reason}" for s in skipped]


def _explain(error: Exception) -> str:
    if isinstance(error, Refusal | PlacesError | JournalError):
        return str(error)
    return f"Something unexpected went wrong: {type(error).__name__}: {error}"
