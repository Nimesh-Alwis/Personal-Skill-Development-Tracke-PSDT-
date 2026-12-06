"""Toodle identity and bundled desktop resources."""

import sys
from pathlib import Path

PRODUCT_NAME = "Toodle"
TAGLINE = "Plan Better. Achieve More."
TITLE = f"{PRODUCT_NAME} — {TAGLINE}"
PUBLISHER = "Nimesh Alwis"
COPYRIGHT = "Copyright © 2026 Nimesh Alwis"
RESOURCE_ROOT = Path(__file__).resolve().parent.parent
ICON_PATH = Path(__file__).with_name("assets") / "toodle.ico"


def set_window_icon(window):
    if sys.platform == "win32":
        window.iconbitmap(str(ICON_PATH))
