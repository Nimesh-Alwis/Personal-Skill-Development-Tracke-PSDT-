"""Use the bundled ASURA icon in desktop windows and the Windows tray."""

import sys
from pathlib import Path

ICON_PATH = Path(__file__).with_name("assets") / "asura.ico"


def set_window_icon(window):
    if sys.platform == "win32":
        window.iconbitmap(str(ICON_PATH))
