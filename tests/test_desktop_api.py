"""Integration checks for the React desktop bridge and its shared SQLite state."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cyber_mission.desktop_api import DesktopAPI


class DesktopAPITests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.api = DesktopAPI(self.folder / "workspace.sqlite3")
        self.addCleanup(self.api._close)
        self.today = self.call("workspace")["today"]

    def call(self, operation, **kwargs):
        reply = self.api.call(operation, kwargs)
        self.assertNotIn("error", reply)
        return reply["data"]

    def test_dashboard_updates_after_task_completion_and_project_removal(self):
        baseline = self.call("workspace")
        project = self.call("save_project", values={"title": "Bridge project", "status": "In Progress"})
        task = self.call("save_task", values={"title": "Bridge task", "project_id": project, "due_date": self.today})
        current = self.call("workspace")
        self.assertEqual(current["counts"]["Active projects"], baseline["counts"]["Active projects"] + 1)
        self.assertEqual(current["counts"]["Due today"], baseline["counts"]["Due today"] + 1)
        self.assertIn(task, {row["id"] for row in self.call("tasks", scope="Due today")})

        self.call("task", action="complete", identifier=task, done=True)
        today = self.call("tasks", scope="Today")
        self.assertEqual(today[-1]["id"], task)
        self.assertEqual(today[-1]["deadline"]["state"], "completed")
        self.assertIn(task, {row["id"] for row in self.call("tasks", scope="active_completed")})

        self.call("project", action="delete", identifier=project)
        self.assertEqual(self.call("workspace")["counts"]["Active projects"], baseline["counts"]["Active projects"])
        self.assertNotIn(task, {row["id"] for row in self.call("tasks", scope="total")})
        self.assertIn(task, {row["id"] for row in self.call("tasks", scope="archive")})

    def test_preferences_and_reflection_survive_restore(self):
        layout = '{"order":["focus"],"hidden":["completed"]}'
        self.call("settings", values={"react_dashboard_layout": layout})
        self.call("review", reflection="Review saved before backup")
        path = self.folder / "snapshot.sqlite3"
        self.api._worker.submit(self.api._file_operation, "backup", path, None).result()
        self.call("review", reflection="Changed since backup")
        preview = self.api._worker.submit(self.api._file_operation, "backup_preview", path, None).result()
        self.assertIn("tasks", preview["summary"])
        self.call("restore", token=preview["token"])
        settings = self.call("workspace")["settings"]
        self.assertEqual(settings["react_dashboard_layout"], layout)
        self.assertEqual(settings["react_today_reflection"], "Review saved before backup")
