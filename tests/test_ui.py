"""Opt-in checks that need a Windows desktop session."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


@unittest.skipUnless(os.environ.get("CYBER_MISSION_TEST_UI") == "1", "requires a desktop session")
class WindowTests(unittest.TestCase):
    def test_navigation_filters_forms_and_resize(self):
        from cyber_mission.app import App, PAGES
        from cyber_mission.store import Store
        from cyber_mission.widgets import Form

        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "ui.sqlite3")
            try:
                app = App(store)
            except Exception:
                store.close()
                raise
            errors = []
            app.report_callback_exception = lambda kind, value, trace: errors.append((kind, value))
            try:
                app.geometry("900x610+0+0")
                app.update()
                for page, _ in PAGES:
                    with self.subTest(page=page):
                        app.show(page)
                        app.update()

                app.show("Roadmap")
                app.update()
                view = app.view
                view.search.insert(0, "Configure Python")
                view.refresh()
                visible = [key for key in view.rows if key.startswith("t")]
                key = next(key for key in visible if view.tasks[int(key[1:])]["title"] == "Configure Python.")
                view.toggle(key)
                self.assertEqual(store.row("tasks", int(key[1:]))["status"], "Completed")
                view.status_filter.set("Not Started")
                view.refresh()
                self.assertNotIn(key, view.rows)

                app.show("Today’s Tasks")
                view = app.view
                view.add_task()
                form = next(child for child in app.winfo_children() if isinstance(child, Form))
                app.update()
                form.inputs["title"].insert(0, "Review practice notes")
                self.assertEqual(form.inputs["estimate_minutes"].get(), "0")
                form.save()
                app.update()
                self.assertTrue(any(view.tasks[int(key[1:])]["title"] == "Review practice notes" for key in view.rows))

                app.show("Learning Journal")
                app.view.edit_new()
                form = next(child for child in app.winfo_children() if isinstance(child, Form))
                app.update()
                form.inputs["title"].insert(0, "Local logs")
                form.save()
                app.update()
                self.assertEqual(len(app.view.records), 1)

                settings = store.settings()
                store.save_settings(settings | {"theme": "Light", "font_size": "16",
                                                "notifications": True})
                app.reload_appearance()
                app.toggle_sidebar()
                app.show("Dashboard")
                app.update()
                self.assertEqual(app.winfo_width(), 900)
                self.assertFalse(errors)
            finally:
                app.close()


if __name__ == "__main__":
    unittest.main()
