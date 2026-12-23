"""The browser the app drives on this computer: to fill in application forms, and to make a PDF of a resume."""

import importlib.util
import os
import sys

from .config import get_settings


def installed() -> bool:
    return importlib.util.find_spec("playwright") is not None


def channel() -> str | None:
    """Which installed browser to use; None for Playwright's own Chromium."""
    return get_settings().autofill_browser_channel or ("msedge" if sys.platform == "win32" else None)


def executable() -> str | None:
    """A browser at an address of its own, for the tests."""
    return os.environ.get("JT_BROWSER_EXECUTABLE") or None
