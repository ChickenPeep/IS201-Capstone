"""Start-up checks the entry scripts run before anything else, so a wrong setup ends in one plain message.

This module must stay readable by old Pythons (no 3.10-only syntax), because its whole job is to run on one.
"""
from __future__ import annotations

import importlib.util
import sys

MINIMUM = (3, 10)
PACKAGES = ("pandas", "seaborn")  # what requirements.txt installs (matplotlib comes with seaborn)


def python_problem(version=None):
    """Return a plain message when this Python is older than 3.10, else None."""
    version = tuple(version or sys.version_info)[:3]
    if version[:2] >= MINIMUM:
        return None
    shown = ".".join(str(part) for part in version)
    return (f"Freight Desk needs Python 3.10 or newer, and this is Python {shown}. "
            "Install a newer Python (python.org) and run it again with that one.")


def packages_problem():
    """Return a plain message naming the packages from requirements.txt this Python is missing, else None."""
    missing = [name for name in PACKAGES if importlib.util.find_spec(name) is None]
    if not missing:
        return None
    return (f"Freight Desk needs {' and '.join(missing)}, which this Python doesn't have yet. "
            "Install them with: python -m pip install -r requirements.txt")


def tkinter_problem():
    """Return a plain message when this Python has no tkinter (so no window can open), else None."""
    try:
        import tkinter  # noqa: F401
    except ImportError:
        version = f"{sys.version_info[0]}.{sys.version_info[1]}"
        return ("The Freight Desk window needs tkinter, which this Python doesn't include. "
                f"The Python from python.org has it; with Homebrew run: brew install python-tk@{version}; "
                "on Ubuntu or Debian run: sudo apt install python3-tk. "
                "(python run_day.py works without it.)")
    return None


def stop_if(problem, code: int = 1) -> None:
    """Print the problem to stderr and exit with code, when there is one."""
    if problem:
        print(problem, file=sys.stderr)
        sys.exit(code)
