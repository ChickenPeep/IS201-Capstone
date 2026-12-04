"""Open the Freight Desk window.

    python app.py

The window keeps its database at freight_desk.db (in this folder), watches data/inbox/ for order files,
and writes reports to output/reports/<date>/.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:  # so the window also opens from another folder
    sys.path.insert(0, str(REPO_ROOT))

# First, before anything that needs Python 3.10 or tkinter: a wrong setup ends in one plain message.
# (This file and freight_desk/startup.py stay readable by older Pythons so these checks can run.)
from freight_desk import startup  # noqa: E402

startup.stop_if(startup.python_problem())
startup.stop_if(startup.tkinter_problem())
startup.stop_if(startup.packages_problem())

import tkinter as tk  # noqa: E402

from freight_desk.gui import theme, widgets  # noqa: E402
from freight_desk.gui.desk import Desk, DeskPaths  # noqa: E402
from freight_desk.gui.main_window import MainWindow  # noqa: E402
from freight_desk.settings import SettingsError, load_settings  # noqa: E402


def main() -> None:
    """Build the window over the standard database and folders, and run it until it is closed."""
    paths = DeskPaths.default()
    try:
        settings = load_settings(paths.reference / "settings.json")
    except SettingsError as error:
        startup.stop_if(str(error))
    widgets.enable_hidpi()  # before the first window exists
    root = tk.Tk()
    widgets.pin_text_scaling(root)  # Windows: tk scaling 1.0, since the layout is in fixed pixels, fonts must be too
    desk = Desk(paths, settings)
    theme.apply(root, desk.settings.theme)
    MainWindow(root, desk)
    root.mainloop()


if __name__ == "__main__":
    main()
