"""Opt-in checks that need a Windows desktop session."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


@unittest.skipUnless(os.environ.get("CYBER_MISSION_TEST_UI") == "1", "requires a desktop session")
class WindowTests(unittest.TestCase):
    def test_workspace_actions_drilldowns_and_completed_today(self):
        from unittest.mock import patch

        from cyber_mission.app import App
        from cyber_mission.store import Store
        from cyber_mission.widgets import SUCCESS, color

        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "workspace-ui.sqlite3")
            app = App(store)
            try:
                project = store.save_project({"title": "Project for deletion"})
                linked = store.save_task(None, None, {"title": "Linked work", "project_id": project})
                day = store.today().isoformat()
                done = store.save_task(None, None, {"title": "Check this today", "due_date": day})
                open_task = store.save_task(None, None, {"title": "Still open today", "due_date": day})
                app.show("Projects")
                view = app.view
                view.select_card(view.records[project])
                self.assertEqual(view.project_title.cget("text"), "Project for deletion")
                self.assertEqual(view.project_actions["Mute"].cget("state"), "normal")
                with patch("cyber_mission.records.messagebox.askyesnocancel", return_value=True):
                    view.project_actions["Delete"].invoke()
                self.assertNotIn(project, view.records)
                self.assertEqual(store.row("tasks", linked)["archived"], 1)

                app.show("Today", query=" today")
                app.complete_task(done, True, selection=f"t{done}")
                tasks = app.view.table
                self.assertEqual(list(tasks.rows), [f"t{open_task}", f"t{done}"])
                self.assertEqual(tasks.tree.set(f"t{done}", "check"), "☑")
                self.assertEqual(tasks.tree.tag_configure("d-completed")["foreground"], color(SUCCESS))
                tasks.tree.selection_set(f"t{open_task}")
                app.view.update_action_panel()
                self.assertEqual(app.view.action_title.cget("text"), "Still open today")

                app.show("Dashboard")
                app.update()
                panel = next(widget for widget in app.view.scroll.winfo_children()
                             if any(getattr(child, "cget", None) and child.__class__.__name__ == "CTkLabel"
                                    and child.cget("text") == "Completed" for child in widget.winfo_children()))
                panel._canvas.event_generate("<Button-1>", x=2, y=2)
                self.assertEqual(app.view.dashboard_scope, "Completed")
                self.assertIn(f"t{done}", app.view.table.rows)
                self.assertTrue(all(row["status"] == "Completed" for row in app.view.table.rows.values()))
            finally:
                app.close()

    def test_asura_quick_add_project_mute_and_import_review(self):
        from cyber_mission.app import App
        from cyber_mission.project_io import markdown_project
        from cyber_mission.project_wizard import preview
        from cyber_mission.store import Store
        from cyber_mission.task_view import show_task_form
        from cyber_mission.widgets import Form

        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "asura-ui.sqlite3")
            app = App(store)
            errors = []
            app.report_callback_exception = lambda kind, value, trace: errors.append((kind, value))
            try:
                app.update()
                form = show_task_form(app, quick=True)
                app.update()
                form.inputs["title"].insert(0, "Standalone UI task")
                form.save()
                standalone, = store.rows("SELECT * FROM tasks WHERE title='Standalone UI task'")
                self.assertIsNone(standalone["project_id"])

                project = store.save_project({"title": "UI project"})
                child = store.save_task(None,None,{"title":"UI project task","project_id":project})
                app.show("Projects")
                app.timer.start(child)
                app.view.mute(store.row("projects",project))
                mute = next(widget for widget in app.winfo_children() if isinstance(widget,Form))
                app.update()
                mute.inputs["reason"].insert(0,"Review later")
                mute.save()
                self.assertEqual(app.timer.state,"idle")
                self.assertEqual(store.row("projects",project)["is_muted"],1)
                app.show("All Tasks",query="UI project task")
                self.assertEqual(app.view.table.rows,{})
                app.undo()
                self.assertEqual(len(app.view.table.rows),1)

                imported=[]
                form=preview(app,markdown_project("# UI import\n## Phase\n### Main\n- [ ] Subtask"),imported.append)
                app.update()
                self.assertEqual(imported,[])
                form.save()
                self.assertEqual(len(imported),1)
                self.assertEqual(store.row("projects",imported[0])["title"],"UI import")
                self.assertFalse(errors)
            finally:
                app.close()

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

                from datetime import date

                chosen = date(2026, 12, 18)
                app.show("Calendar", selected=chosen)
                view = app.view
                form = view.add_task()
                app.update()
                form.inputs["title"].insert(0, "Review practice notes")
                self.assertEqual(form.inputs["estimate_minutes"].get(), "0")
                self.assertEqual(form.inputs["due_date"].get(), chosen.isoformat())
                form.save()
                app.update()
                self.assertTrue(any(row["title"] == "Review practice notes" for row in view.tasks.rows.values()))
                app.show("All Tasks", query="Review practice notes")
                self.assertEqual(len(app.view.table.rows), 1)
                app.view.style.set("Kanban")
                app.view.refresh()
                app.update()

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
