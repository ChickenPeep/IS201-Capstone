"""Open the Freight Desk window.

    python app.py

The window keeps its database at freight_desk.db (in this folder), watches data/inbox/ for order files,
and writes reports to output/reports/<date>/.
"""
from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:  # so the window also opens from another folder
    sys.path.insert(0, str(REPO_ROOT))

from freight_desk.gui import theme, widgets  # noqa: E402
from freight_desk.gui.desk import Desk, DeskPaths  # noqa: E402
from freight_desk.gui.main_window import MainWindow  # noqa: E402


def main() -> None:
    """Build the window over the standard database and folders, and run it until it is closed."""
    widgets.enable_hidpi()  # before the first window exists
    root = tk.Tk()
    widgets.pin_text_scaling(root)  # Windows: text drawn at 100%-scaling size so it fits the layout
    desk = Desk(DeskPaths.default())
    theme.apply(root, desk.settings.theme)
    MainWindow(root, desk)
    root.mainloop()


if __name__ == "__main__":
    main()
