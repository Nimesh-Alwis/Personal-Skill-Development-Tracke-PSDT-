import sqlite3
import sys


if __name__ == "__main__":
    if "--classic" in sys.argv:
        from cyber_mission.app import run
    else:
        from cyber_mission.desktop import run

    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("NimeshAlwis.Toodle")
    try:
        run()
    except (OSError, ValueError, sqlite3.Error) as error:
        if sys.platform != "win32":
            raise
        ctypes.windll.user32.MessageBoxW(None, str(error), "Unable to open Toodle", 0x10)
        raise SystemExit(1) from error
