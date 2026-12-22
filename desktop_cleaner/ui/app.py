import ctypes
import hashlib
import os
import sys
import traceback
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QLockFile, Qt
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from desktop_cleaner.ui import style
from desktop_cleaner.ui.window import Window


class OnlyCopy:
    """Lets one copy of the app run for a data folder. A second one shows the first and ends."""

    def __init__(self, data: Path):
        data.mkdir(parents=True, exist_ok=True)
        self._lock = QLockFile(str(data / "app.lock"))
        self._lock.setStaleLockTime(0)
        key = hashlib.sha256(os.path.normcase(data.resolve()).encode()).hexdigest()[:16]
        self._name = f"DesktopCleaner-{key}"
        self._server: QLocalServer | None = None

    def start(self, show: Callable[[], None]) -> bool:
        if not self._lock.tryLock(0):
            # Only the program the owner has just started may give the first window the focus.
            ctypes.windll.user32.AllowSetForegroundWindow(-1)
            socket = QLocalSocket()
            socket.connectToServer(self._name)
            socket.waitForConnected(1000)
            return False
        self._server = QLocalServer()
        self._server.newConnection.connect(
            lambda: (self._server.nextPendingConnection().deleteLater(), show()))
        self._server.listen(self._name)
        return True

    def stop(self) -> None:
        if self._server:
            self._server.close()
        self._lock.unlock()


def show_unexpected(kind, error, trace) -> None:
    """The packaged app has no terminal, so an error in the window would pass unnoticed."""
    box = QMessageBox(QMessageBox.Critical, "Desktop Cleaner",
                      f"Something unexpected went wrong: {kind.__name__}: {error}")
    box.setTextFormat(Qt.PlainText)
    box.setDetailedText("".join(traceback.format_exception(kind, error, trace)))
    box.exec()


def run(data: Path) -> int:
    app = QApplication(sys.argv[:1])
    app.setApplicationDisplayName("Desktop Cleaner")
    style.apply(app)
    sys.excepthook = show_unexpected
    windows: list[Window] = []
    only = OnlyCopy(data)
    if not only.start(lambda: [w.bring_to_front() for w in windows]):
        return 0
    try:
        windows.append(Window(data))
        windows[0].show()
        return app.exec()
    finally:
        only.stop()
