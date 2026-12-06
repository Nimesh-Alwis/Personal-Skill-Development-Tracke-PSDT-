"""Release startup must preserve existing data and start clean for new users."""

import os
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from cyber_mission.store import Store
from cyber_mission.workspace import DATABASE, open_workspace


class WorkspaceTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.local = Path(folder.name)
        settings = patch.dict(os.environ, {"LOCALAPPDATA": folder.name, "TOODLE_DATA_DIR": "",
                                          "SAJORA_DATA_DIR": "", "CYBER_MISSION_DATA_DIR": ""})
        settings.start()
        self.addCleanup(settings.stop)

    def test_new_workspace_starts_empty(self):
        store = open_workspace()
        try:
            self.assertEqual(store.path, self.local / "SAJORA" / "data" / DATABASE)
            for table in ("tasks", "projects", "phases", "roadmaps", "journal", "study_sessions"):
                self.assertEqual(store.rows(f"SELECT id FROM {table}"), [])
            self.assertEqual(store.settings()["theme"], "Dark")
        finally:
            store.close()

    def test_migration_keeps_data_ids_backups_and_original(self):
        old = Store(self.local / "Cyber Mission" / DATABASE, seed_demo=False)
        try:
            project = old.save_project({"title": "Legacy project"})
            task = old.save_task(None, None, {"title": "Legacy task", "project_id": project})
            old.set_completed(task, True)
            with old.conn:
                old._update("projects", project, {"is_muted": 1})
                old._set_settings({"theme": "Light", "display_name": "My workspace"})
        finally:
            old.close()
        original = old.path.read_bytes()
        for _ in range(2):
            store = open_workspace()
            try:
                self.assertEqual(store.row("tasks", task)["project_id"], project)
                self.assertEqual(store.row("tasks", task)["status"], "Completed")
                self.assertEqual(store.row("projects", project)["is_muted"], 1)
                self.assertEqual(store.settings()["display_name"], "My workspace")
                self.assertEqual(store.settings()["theme"], "Light")
            finally:
                store.close()
        self.assertEqual(original, old.path.read_bytes())
        self.assertEqual(len(list((self.local / "SAJORA" / "backups").glob("toodle-before-migration-*.sqlite3"))), 1)

    def test_existing_workspace_takes_precedence_over_legacy_database(self):
        selected = self.local / "SAJORA" / "data" / DATABASE
        other = self.local / "ASURA" / DATABASE
        for path, name in ((selected, "Current workspace"), (other, "Old workspace")):
            store = Store(path, seed_demo=False)
            try:
                with store.conn:
                    store._set_settings({"display_name": name})
            finally:
                store.close()
        store = open_workspace()
        try:
            self.assertEqual(store.path, selected)
            self.assertEqual(store.settings()["display_name"], "Current workspace")
        finally:
            store.close()

    def test_invalid_legacy_database_is_not_copied(self):
        legacy = self.local / "Cyber Mission" / DATABASE
        legacy.parent.mkdir()
        legacy.write_bytes(b"Not a SQLite database")
        with self.assertRaises(sqlite3.DatabaseError) as caught:
            open_workspace()
        self.assertIn("database", str(caught.exception).lower())
        self.assertFalse((self.local / "SAJORA" / "data" / DATABASE).exists())
