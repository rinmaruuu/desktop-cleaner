"""Opens the window on made-up files in a temporary folder, to click around safely.

Run: .venv\\Scripts\\python -m tests.try_window
"""

import shutil
import sys
import tempfile
from pathlib import Path

from PySide6.QtWidgets import QApplication

from desktop_cleaner import recycle
from desktop_cleaner.recycle import Bin
from desktop_cleaner.ui import style
from desktop_cleaner.ui.window import Window
from tests.cleaning import data_folder
from tests.world import World


def main() -> int:
    app = QApplication([])
    style.apply(app)
    with tempfile.TemporaryDirectory(prefix="dc_try_", ignore_cleanup_errors=True) as root:
        root = Path(root)
        (root / "bin").mkdir()
        # The made-up files must not end up in the real Recycle Bin.
        recycle.send2trash = lambda path: shutil.move(path, root / "bin")
        recycle.bin_for = lambda path: Bin(10**9, 0)
        world = World(root / "home").with_archive().with_desktop()
        data = data_folder(world)
        world.settings.save(data / "settings.json")
        window = Window(data)
        window.setWindowTitle("Desktop Cleaner (made-up files)")
        window.show()
        return app.exec()


if __name__ == "__main__":
    sys.exit(main())
