"""Optional Windows tray actions. Tk callbacks are queued onto the UI thread."""
import os
import subprocess
import sys
from pathlib import Path


def startup(enabled):
    if os.name != "nt":
        return
    import winreg

    key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    if getattr(sys, "frozen", False):
        args = [sys.executable]
    else:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        args = [str(pythonw if pythonw.exists() else Path(sys.executable)),
                str(Path(__file__).resolve().parent.parent / "main.py")]
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as registry:
        if enabled:
            winreg.SetValueEx(registry, "Cyber Mission", 0, winreg.REG_SZ, subprocess.list2cmdline(args))
        else:
            try:
                winreg.DeleteValue(registry, "Cyber Mission")
            except FileNotFoundError:
                pass


def create_icon(send):
    if os.name != "nt":
        raise ValueError("System tray mode is available on Windows.")
    import pystray
    from PIL import Image, ImageDraw

    bitmap = Image.new("RGBA", (64, 64), "#1B1B1B")
    draw = ImageDraw.Draw(bitmap)
    draw.rounded_rectangle((4, 4, 59, 59), radius=12, fill="#101010", outline="#FF7139", width=3)
    for top in (17, 29, 41):
        draw.line((15, top + 3, 20, top + 8, 27, top), width=3, fill="#FF7139")
        draw.line((33, top + 5, 48, top + 5), width=2, fill="#F5F2E9")

    def item(text, key, default=False):
        return pystray.MenuItem(text, lambda _icon, _item: send(key), default=default)

    icon = pystray.Icon("ASURA", bitmap, "ASURA", pystray.Menu(
        item("Open ASURA", "dashboard", default=True), item("Quick add task", "quick"),
        item("Start focus session", "focus"), item("Pause / resume notifications", "notifications"),
        item("View urgent tasks", "urgent"), item("View study timer", "timer"), item("Exit", "exit"),
    ))
    icon.run_detached()
    return icon
