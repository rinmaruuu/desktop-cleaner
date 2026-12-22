"""Opens the window on made-up files in a temporary folder, to click around safely.

Run: .venv\\Scripts\\python -m tests.try_window
"""

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))     # also when run as a file

from PySide6.QtCore import QTimer                       # noqa: E402
from PySide6.QtWidgets import QApplication              # noqa: E402

from desktop_cleaner import recycle                     # noqa: E402
from desktop_cleaner.recycle import Bin                 # noqa: E402
from desktop_cleaner.ui import style                    # noqa: E402
from desktop_cleaner.ui.window import Window            # noqa: E402
from tests.cleaning import data_folder                  # noqa: E402
from tests.world import World                           # noqa: E402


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
        if "--close" in sys.argv:       # only checks that it starts
            QTimer.singleShot(200, app.quit)
        return app.exec()


if __name__ == "__main__":
    sys.exit(main())
