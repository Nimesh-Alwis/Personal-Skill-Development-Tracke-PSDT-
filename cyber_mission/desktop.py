"""Host Toodle's compiled interface in a native Windows window."""

import json
import logging
from os import name
from queue import Empty, SimpleQueue
from threading import Event

from .desktop_api import DesktopAPI
from .branding import ICON_PATH, PRODUCT_NAME, RESOURCE_ROOT, TITLE
from .tray import create_icon


def run(on_ready=None):
    import webview

    index = RESOURCE_ROOT / "frontend" / "dist" / "index.html"
    if not index.is_file():
        raise SystemExit("Build the Toodle frontend first with npm --prefix frontend run build.")

    api = DesktopAPI()
    closing = Event()
    finished = Event()
    exiting = Event()
    commands = SimpleQueue()
    tray = None
    preferences = {}

    def hide_window():
        if not tray or not tray.visible or exiting.is_set():
            return
        if preferences.get("track_in_tray") != "1":
            api.call("timer", {"action": "pause"})
        window.hide()

    def on_close():
        if tray and tray.visible and not exiting.is_set():
            hide_window()
            return False
        closing.set()

    def on_minimize():
        if preferences.get("minimize_to_tray") == "1":
            hide_window()

    def send_tray_command(command):
        if command == "exit":
            exiting.set()
            window.destroy()
            return
        window.show()
        window.restore()
        window.run_js(f"window.dispatchEvent(new CustomEvent('toodle-tray',"
                      f"{{detail:{json.dumps(command)}}}))")

    def pulse():
        nonlocal tray, preferences
        try:
            if on_ready is not None:
                on_ready(window, api)
            while not closing.is_set():
                try:
                    if window.events.loaded.is_set():
                        preferences = api._worker.submit(api._db_settings).result()
                        tray_enabled = name == "nt" and preferences.get("tray") == "1"
                        if tray_enabled and tray is None:
                            tray = create_icon(commands.put)
                        elif not tray_enabled and tray:
                            tray.stop()
                            tray = None
                        try:
                            command = commands.get_nowait()
                        except Empty:
                            pass
                        else:
                            if command == "exit":
                                send_tray_command(command)
                                break
                            send_tray_command(command)
                        notices = api._worker.submit(api._pulse).result()
                        if notices:
                            detail = notices[0]["title"] if len(notices) == 1 else f"{len(notices)} task reminders"
                            if tray:
                                tray.notify(detail, PRODUCT_NAME)
                            else:
                                window.run_js(f"window.dispatchEvent(new CustomEvent('toodle-reminder',"
                                              f"{{detail:{json.dumps(detail)}}}))")
                except Exception:
                    logging.exception("Toodle background update failed")
                closing.wait(1)
        finally:
            if tray:
                tray.stop()
            finished.set()

    try:
        window = webview.create_window(TITLE, str(index), js_api=api,
                                       width=1340, height=850, min_size=(720, 540), text_select=True)
        api._window = window
        window.events.closing += on_close
        window.events.minimized += on_minimize
        webview.start(pulse, gui="edgechromium" if name == "nt" else None, http_server=True,
                      icon=str(ICON_PATH))
    finally:
        closing.set()
        finished.wait(3)
        api._close()
