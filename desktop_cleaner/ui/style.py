from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QPalette
from PySide6.QtWidgets import (QApplication, QFrame, QLabel, QScrollArea, QSizePolicy, QVBoxLayout,
                               QWidget)

STYLE = """
* { font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 14px; color: #1b2027; }
QMainWindow, QScrollArea, #page { background: #f4f5f7; border: none; }
#bar { background: #ffffff; border-bottom: 1px solid #dde1e6; }
#footer { background: #ffffff; border-top: 1px solid #dde1e6; }
#title { font-size: 24px; font-weight: 600; }
#heading { font-size: 16px; font-weight: 600; }
#name { font-weight: 600; }
#muted { color: #56606b; }
#problem { color: #a4201a; }
#card { background: #ffffff; border: 1px solid #dde1e6; border-radius: 8px; }
#card[answered="true"] { border-color: #9db8e2; }
#banner { background: #fff6dc; border: 1px solid #e9d59a; border-radius: 8px; }
#chip { background: #fff0cc; color: #6b4a00; border-radius: 4px; padding: 1px 7px; font-size: 12px; }
#chip[kind="calm"] { background: #d6e2f7; color: #1d4a94; }
#preview { background: #f4f5f7; border: 1px solid #e4e7eb; border-radius: 6px; padding: 6px;
           font-size: 11px; color: #3b444e; }
QCheckBox:disabled { color: #8b949e; }
QPushButton { background: #ffffff; border: 1px solid #c3c9d1; border-radius: 6px;
              padding: 7px 14px; }
QPushButton:hover { background: #f0f3f7; }
QPushButton:focus { border-color: #2a62bd; }
QPushButton:disabled { color: #8b949e; background: #f4f5f7; border-color: #dde1e6; }
QPushButton#primary { background: #2a62bd; border-color: #2a62bd; color: #ffffff; font-weight: 600; }
QPushButton#primary:hover { background: #2355a6; }
QPushButton#primary:focus { border-color: #12305f; }
QPushButton#primary:disabled { background: #c9d2df; border-color: #c9d2df; color: #ffffff; }
QPushButton#big { background: #2a62bd; border: 1px solid #2a62bd; color: #ffffff; font-size: 20px;
                  font-weight: 600; padding: 18px 64px; border-radius: 10px; }
QPushButton#big:hover { background: #2355a6; }
QPushButton#big:focus { border-color: #12305f; }
QPushButton#quiet { background: transparent; border-color: transparent; color: #2a62bd;
                    padding: 5px 8px; }
QPushButton#quiet:hover { background: #e9eff9; }
QPushButton#quiet:focus { border-color: #2a62bd; }
QPushButton#quiet:disabled { color: #8b949e; }
QPushButton#option { text-align: left; padding: 0; border-color: #d3d8de; }
QPushButton#option:checked { background: #e9eff9; border: 2px solid #2a62bd; }
QPushButton#option:focus { border-color: #2a62bd; }
QLineEdit { background: #ffffff; border: 1px solid #c3c9d1; border-radius: 6px; padding: 6px 8px;
            selection-background-color: #2a62bd; selection-color: #ffffff; }
QLineEdit:focus { border-color: #2a62bd; }
QLineEdit:disabled { background: #f4f5f7; color: #56606b; }
QProgressBar { background: #dde1e6; border: none; border-radius: 3px; max-height: 6px; }
QProgressBar::chunk { background: #2a62bd; border-radius: 3px; }
QMenu { background: #ffffff; border: 1px solid #c3c9d1; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 4px; }
QMenu::item:selected { background: #e9eff9; }
QMenu::separator { height: 1px; background: #dde1e6; margin: 4px 8px; }
QTableWidget { background: #ffffff; border: 1px solid #dde1e6; border-radius: 6px;
               gridline-color: #e8ebee; }
QHeaderView::section { background: #f4f5f7; border: none; border-bottom: 1px solid #dde1e6;
                       padding: 6px; color: #56606b; font-size: 12px; }
"""


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    palette = QPalette(app.palette())
    palette.setColor(QPalette.PlaceholderText, "#79838e")
    app.setPalette(palette)
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(STYLE)


class Label(QLabel):
    """Plain text that may break inside long file names and paths."""

    def __init__(self, text: str = "", kind: str = ""):
        super().__init__()
        self.setObjectName(kind)
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        policy = QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setText(text)

    def setText(self, text: str) -> None:
        for mark in "\\_-.":
            text = text.replace(mark, mark + "\u200b")
        super().setText(text)


def fixed_label(text: str, width: int) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setFixedWidth(width)
    return label


class Page(QWidget):
    """The content of a scroll area."""

    def __init__(self):
        super().__init__()
        self.setObjectName("page")

    # Qt would reserve the height that wrapped text needs at the minimum width.
    def minimumSizeHint(self) -> QSize:
        return QSize(super().minimumSizeHint().width(), 0)


def scroll_page() -> tuple[QScrollArea, QVBoxLayout]:
    area, page = QScrollArea(), Page()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setWidget(page)
    layout = QVBoxLayout(page)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(12)
    return area, layout


def chip(text: str, calm: bool = False) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setObjectName("chip")
    label.setProperty("kind", "calm" if calm else "")
    label.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Maximum)
    return label


def frame(kind: str) -> QFrame:
    result = QFrame()
    result.setObjectName(kind)
    result.setAttribute(Qt.WA_StyledBackground)
    return result
