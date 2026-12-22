import time
from collections.abc import Callable

from PySide6.QtCore import QThread, Signal


class _Stopped(Exception):
    pass


class Work(QThread):
    """Runs one job beside the window. The job gets a function that reports what it is doing."""

    progressed = Signal(str)
    succeeded = Signal(object)
    failed = Signal(object)

    def __init__(self, job: Callable[[Callable[[str], None]], object], can_stop: bool):
        super().__init__()
        self._job, self.can_stop = job, can_stop
        self._stopping, self._reported = False, 0.0

    def stop(self) -> None:
        self._stopping = True

    def run(self) -> None:
        try:
            result = self._job(self._report)
        except _Stopped:
            return
        except Exception as error:      # shown to the owner; a thread must not end silently
            self.failed.emit(error)
        else:
            self.succeeded.emit(result)

    def _report(self, text: str) -> None:
        if self._stopping and self.can_stop:
            raise _Stopped
        if time.monotonic() - self._reported > 0.05:
            self._reported = time.monotonic()
            self.progressed.emit(text)
