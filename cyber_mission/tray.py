"""Optional Windows tray actions. Tk callbacks are queued onto the UI thread."""
import os
import subprocess
import sys
from pathlib import Path

from .branding import ICON_PATH, PRODUCT_NAME


def startup(enabled, *, classic=True):
    if os.name != "nt":
        return
    import winreg

    key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    if getattr(sys, "frozen", False):
        args = [sys.executable]
    else:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        args = [str(pythonw if pythonw.exists() else Path(sys.executable)),
                str(Path(__file__).resolve().parent.parent / "desktop_main.py")]
    if classic:
        args.append("--classic")
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as registry:
        if enabled:
            winreg.SetValueEx(registry, PRODUCT_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(args))
        else:
            try:
                winreg.DeleteValue(registry, PRODUCT_NAME)
            except FileNotFoundError:
                pass


def create_icon(send):
    if os.name != "nt":
        raise ValueError("System tray mode is available on Windows.")
    import pystray
    from PIL import Image

    with Image.open(ICON_PATH) as icon:
        bitmap = icon.ico.getimage((64, 64)).copy()

    def item(text, key, default=False):
        return pystray.MenuItem(text, lambda _icon, _item: send(key), default=default)

    icon = pystray.Icon(PRODUCT_NAME, bitmap, PRODUCT_NAME, pystray.Menu(
        item(f"Open {PRODUCT_NAME}", "dashboard", default=True), item("Quick add task", "quick"),
        item("Start focus session", "focus"), item("Pause / resume notifications", "notifications"),
        item("View urgent tasks", "urgent"), item("View study timer", "timer"), item("Exit", "exit"),
    ))
    icon.run_detached()
    return icon
