"""Starting the app: the try-out script and the packaged program."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from desktop_cleaner.ui import app as application

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("form", [["-m", "tests.try_window"], [str(ROOT / "tests/try_window.py")]])
def test_try_out_window_opens(form, tmp_path):
    where = ROOT if form[0] == "-m" else tmp_path
    result = subprocess.run([sys.executable, *form, "--close"], cwd=where, capture_output=True,
                            text=True, timeout=60, env=os.environ)
    assert (result.returncode, result.stderr) == (0, "")


def test_unexpected_error_is_shown(monkeypatch):
    created = QApplication.instance() or QApplication([])
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append((box.text(), box.detailedText())))
    try:
        raise RuntimeError("something odd")
    except RuntimeError:
        application.show_unexpected(*sys.exc_info())
    (text, details), = shown
    assert "something odd" in text and "test_unexpected_error_is_shown" in details
    assert created
