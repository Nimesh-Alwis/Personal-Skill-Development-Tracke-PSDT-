"""Host ASURA's compiled interface in a native Windows window."""

import json
import logging
from os import name
from pathlib import Path
from threading import Event

from .desktop_api import DesktopAPI


def run(on_ready=None):
    import webview

    root = Path(__file__).resolve().parent.parent
    index = root / "frontend" / "dist" / "index.html"
    if not index.is_file():
        raise SystemExit("Build the ASURA frontend first with npm --prefix frontend run build.")

    api = DesktopAPI()
    closing = Event()
    finished = Event()

    def pulse():
        try:
            if on_ready is not None:
                on_ready(window, api)
            while not closing.is_set():
                try:
                    if window.events.loaded.is_set():
                        notices = api._worker.submit(api._pulse).result()
                        if notices:
                            detail = notices[0]["title"] if len(notices) == 1 else f"{len(notices)} task reminders"
                            window.run_js(f"window.dispatchEvent(new CustomEvent('asura-reminder',"
                                          f"{{detail:{json.dumps(detail)}}}))")
                except Exception:
                    logging.exception("ASURA background update failed")
                closing.wait(1)
        finally:
            finished.set()

    try:
        window = webview.create_window("ASURA", str(index), js_api=api,
                                       width=1340, height=850, min_size=(720, 540), text_select=True)
        api._window = window
        window.events.closing += closing.set
        webview.start(pulse, gui="edgechromium" if name == "nt" else None, http_server=True,
                      icon=str(root / "cyber_mission" / "assets" / "asura.ico"))
    finally:
        closing.set()
        finished.wait(3)
        api._close()
