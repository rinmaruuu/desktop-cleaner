import html
from pathlib import Path

from PySide6.QtCore import (QBuffer, QByteArray, QObject, QRunnable, QSize, Qt, QThreadPool,
                            Signal)
from PySide6.QtGui import QImage, QImageReader, QPainter, QPixmap
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from desktop_cleaner import winfs
from desktop_cleaner.desktop import Item
from desktop_cleaner.text import read_document

SIZE = QSize(190, 220)
_MAX_BYTES = 60 * 2**20
_IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}

_pool = QThreadPool()
_pool.setMaxThreadCount(2)


def stop_loading() -> None:
    """After this no preview has a file open, so the files can be moved."""
    _pool.clear()
    _pool.waitForDone()


def _render(item: Item) -> tuple[QImage | None, str]:
    if item.kind != "file":
        names = [m.name for m in item.members()]
        more = f"\n… and {len(names) - 14} more" if len(names) > 14 else ""
        return None, "\n".join(names[:14]) + more
    suffix = item.path.suffix.lower()
    if item.size > _MAX_BYTES:
        return None, "Too big for a preview"
    # Everything is read into memory: an open file could not be moved.
    data = Path(winfs.long(item.path)).read_bytes()
    if suffix in _IMAGES or suffix == ".pdf":
        buffer = QBuffer()
        buffer.setData(QByteArray(data))
        buffer.open(QBuffer.ReadOnly)
        image = _pdf_page(buffer) if suffix == ".pdf" else _picture(buffer)
        if image is not None and not image.isNull():
            return image, ""
    document = read_document(item.name, data)
    lines = [line for line in document.text.splitlines() if line.strip()]
    return None, "\n".join(line[:80] for line in lines[:16])


def _picture(buffer: QBuffer) -> QImage:
    reader = QImageReader(buffer)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid():
        wanted = size.scaled(SIZE * 2, Qt.KeepAspectRatio)
        if wanted.width() < size.width():
            reader.setScaledSize(wanted)
    return reader.read()


def _pdf_page(buffer: QBuffer) -> QImage | None:
    document = QPdfDocument()
    document.load(buffer)
    try:
        if document.pageCount() < 1:
            return None
        size = document.pagePointSize(0).toSize().scaled(SIZE * 2, Qt.KeepAspectRatio)
        page = document.render(0, size)
        paper = QImage(page.size(), QImage.Format_RGB32)
        paper.fill(Qt.white)
        painter = QPainter(paper)
        painter.drawImage(0, 0, page)
        painter.end()
        return paper
    finally:
        document.close()


class _Signals(QObject):
    ready = Signal(int, object, str)


class _Load(QRunnable):
    def __init__(self, number: int, item: Item):
        super().__init__()
        self.number, self.item, self.signals = number, item, _Signals()

    def run(self) -> None:
        try:
            image, text = _render(self.item)
        except Exception:       # a preview is only a help
            image, text = None, ""
        self.signals.ready.emit(self.number, image, text or ("" if image else "No preview"))


class Preview(QWidget):
    """First page, picture or first lines of the files of one card."""

    def __init__(self, items: list[Item]):
        super().__init__()
        self._items, self._number, self._results = items, 0, {}
        self._loads = []
        self.setFixedWidth(SIZE.width())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._view = QLabel("Loading…")
        self._view.setObjectName("preview")
        self._view.setTextFormat(Qt.PlainText)
        self._view.setFixedSize(SIZE)
        self._view.setWordWrap(True)
        self._view.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._view.setAccessibleName("Preview")
        layout.addWidget(self._view)
        self._name, self._position = QLabel(), QLabel()
        for label in (self._name, self._position):
            label.setObjectName("muted")
            label.setTextFormat(Qt.PlainText)
        self.next_button = QPushButton("Next file")
        self.next_button.setObjectName("quiet")
        self.next_button.clicked.connect(lambda: self.show_item((self._number + 1) % len(items)))
        if len(items) > 1:
            row = QHBoxLayout()
            layout.addWidget(self._name)
            row.addWidget(self._position, 1)
            row.addWidget(self.next_button)
            layout.addLayout(row)
        layout.addStretch()
        self.show_item(0)

    @property
    def shown_name(self) -> str:
        return self._items[self._number].name

    @property
    def loaded(self) -> bool:
        return self._number in self._results

    @property
    def has_image(self) -> bool:
        return self.loaded and self._results[self._number][0] is not None

    @property
    def text(self) -> str:
        return self._results[self._number][1] if self.loaded else ""

    def show_item(self, number: int) -> None:
        self._number = number
        # One line: a wrapped text would need another height than the layout reserves.
        self._name.setText(self._name.fontMetrics().elidedText(
            self.shown_name, Qt.ElideMiddle, SIZE.width() - 6))
        self._name.setToolTip(html.escape(self.shown_name))
        self._position.setText(f"{number + 1} of {len(self._items)}")
        if self.loaded:
            self._show()
            return
        self._view.setPixmap(QPixmap())
        self._view.setText("Loading…")
        load = _Load(number, self._items[number])
        load.signals.ready.connect(self._ready)
        self._loads.append(load.signals)
        _pool.start(load)

    def _ready(self, number: int, image: QImage | None, text: str) -> None:
        self._results[number] = (image, text)
        if number == self._number:
            self._show()

    def _show(self) -> None:
        image, text = self._results[self._number]
        if image is None:
            self._view.setPixmap(QPixmap())
            self._view.setAlignment(Qt.AlignTop | Qt.AlignLeft)
            self._view.setText(text)
            return
        ratio = self.devicePixelRatioF()
        space = (SIZE - QSize(14, 14)) * ratio
        picture = QPixmap.fromImage(image)
        if picture.width() > space.width() or picture.height() > space.height():
            picture = picture.scaled(space, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        picture.setDevicePixelRatio(ratio)
        self._view.setAlignment(Qt.AlignCenter)
        self._view.setPixmap(picture)
