import csv
import json
import sqlite3
import unittest
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from cyber_mission import transfer
from cyber_mission.progress import report
from cyber_mission.store import PROJECT_FIELDS, Store
from cyber_mission.timer import StudyTimer


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.today = date(2026, 12, 5)
        self.db = Store(self.root / "main.sqlite3", today=lambda: self.today)
        self.addCleanup(self.db.close)

    def empty_tree(self):
        for phase in self.db.tree()[0]:
            self.db.delete("phases", phase["id"])
        return self.db.save_phase({"title": "Test phase", "start_date": "2026-12-05",
                                   "due_date": "2026-12-07"})

    def test_seed_and_restart(self):
        phases, tasks = self.db.tree()
        parents = {task["parent_id"] for task in tasks}
        self.assertEqual(len(phases), 6)
        self.assertEqual(sum(task["id"] not in parents for task in tasks), 285)
        totals = report(self.db)["totals"]
        self.assertEqual((totals["total"], totals["Completed"]), (625, 0))
        self.assertEqual(report(self.db)["days_remaining"], 35)
        self.assertEqual(len(self.db.rows("SELECT * FROM projects")), 9)

        leaf = next(task for task in tasks if task["id"] not in parents and not task["recurring"])
        self.db.set_completed(leaf["id"], True)
        reopened = Store(self.db.path, today=lambda: self.today)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.row("tasks", leaf["id"])["status"], "Completed")
        self.assertEqual(len(reopened.tree()[1]), len(tasks))

    def test_hierarchy_rollup_and_reopen(self):
        phase = self.empty_tree()
        root = self.db.save_task(phase, None, {"title": "Main"})
        middle = self.db.save_task(phase, root, {"title": "Group"})
        a = self.db.save_task(phase, middle, {"title": "A"})
        b = self.db.save_task(phase, middle, {"title": "B"})
        self.db.set_completed(a, True)
        self.assertEqual(self.db.row("tasks", middle)["status"], "In Progress")
        self.db.set_completed(b, True)
        self.assertEqual(self.db.row("tasks", root)["status"], "Completed")
        self.assertEqual(report(self.db)["totals"]["Completed"], 2)
        self.db.set_completed(a, False)
        self.assertEqual(self.db.row("tasks", root)["status"], "In Progress")
        self.assertEqual(report(self.db)["totals"]["total"], 2)
        self.db.set_completed(root, True)
        self.assertEqual(report(self.db)["totals"]["Completed"], 2)

    def test_tree_edits_are_ordered_and_preserve_completion(self):
        phase = self.empty_tree()
        other = self.db.save_phase({"title": "Destination"})
        first = self.db.save_task(phase, None, {"title": "First"})
        second = self.db.save_task(phase, None, {"title": "Second"})
        child = self.db.save_task(phase, first, {"title": "Child", "status": "Completed"})
        self.db.reorder("tasks", second, -1)
        self.assertEqual([t["id"] for t in self.db.tree()[1] if t["parent_id"] is None], [second, first])
        self.db.reorder("phases", other, -1)
        self.assertEqual(self.db.tree()[0][0]["id"], other)
        with self.assertRaisesRegex(ValueError, "descendants"):
            self.db.save_task(phase, child, self.db.row("tasks", first), first)
        grandchild = self.db.save_task(phase, child, {"title": "Subtask", "status": "Completed"})
        with self.assertRaisesRegex(ValueError, "four roadmap levels"):
            self.db.save_task(phase, second, self.db.row("tasks", first), first)

        self.db.save_task(other, None, self.db.row("tasks", first), first)
        self.assertEqual(self.db.row("tasks", grandchild)["phase_id"], other)
        self.assertEqual(self.db.row("tasks", grandchild)["status"], "Completed")
        copy = self.db.duplicate(first)
        self.assertEqual(self.db.row("tasks", copy)["status"], "Not Started")
        self.assertEqual(len(self.db.subtree(copy)), 3)
        self.db.delete("phases", other)
        self.assertEqual([t["id"] for t in self.db.tree()[1]], [second])

    def test_daily_completions_are_independent_and_planned_by_occurrence(self):
        phase = self.empty_tree()
        main = self.db.save_task(phase, None, {"title": "English"})
        practice = self.db.save_task(phase, main, {"title": "Speak", "recurring": True})
        self.db.set_completed(practice, True, "2026-12-05")
        self.db.set_completed(practice, True, "2026-12-05")
        self.assertEqual(report(self.db)["totals"]["Completed"], 1)
        self.assertEqual(report(self.db, "2026-12-06", "2026-12-07")["totals"]["Completed"], 0)
        self.assertEqual(self.db.row("tasks", main)["status"], "In Progress")

        for day in (6, 7):
            self.today = date(2026, 12, day)
            self.db.set_completed(practice, True)
        self.assertEqual(self.db.row("tasks", main)["status"], "Completed")
        self.db.set_completed(practice, False, "2026-12-06")
        self.assertEqual(report(self.db)["totals"]["Completed"], 2)
        self.assertEqual(self.db.row("tasks", main)["status"], "In Progress")
        reopened = Store(self.db.path, today=lambda: self.today)
        self.addCleanup(reopened.close)
        self.assertEqual(report(reopened)["totals"]["Completed"], 2)

    def test_analytics_study_and_overdue(self):
        phase = self.empty_tree()
        task = self.db.save_task(phase, None, {
            "title": "Logs", "status": "In Progress", "due_date": "2026-12-04",
            "actual_minutes": "30", "actual_on": "2026-12-04",
        })
        self.db.add_sessions(task, {"2026-12-05": 900})
        stats = report(self.db)
        self.assertEqual(stats["totals"]["overdue"], 1)
        self.assertEqual(stats["seconds_by_category"]["Test phase"], 2700)
        filtered = report(self.db, "2026-12-05", "2026-12-05")
        self.assertEqual(filtered["totals"]["total"], 0)
        self.assertEqual(filtered["seconds_by_day"]["2026-12-05"], 900)
        self.db.delete("tasks", task)
        self.assertEqual(sum(report(self.db)["seconds_by_day"].values()), 900)

    def test_daily_history_survives_switching_repeat_off(self):
        phase = self.empty_tree()
        task = self.db.save_task(phase, None, {"title": "Speaking", "recurring": True})
        self.db.set_completed(task, True)
        self.db.save_task(phase, None, self.db.row("tasks", task) | {"recurring": False}, task)
        self.assertEqual(report(self.db)["totals"]["Completed"], 1)
        self.assertEqual(report(self.db)["totals"]["total"], 2)
        exported = self.root / "roadmap.json"
        transfer.export_roadmap(self.db, exported)
        transfer.import_roadmap(self.db, exported)
        self.assertEqual(report(self.db)["totals"]["Completed"], 2)

    def test_timer_ends_after_focus_duration_without_completing_task(self):
        phase = self.empty_tree()
        task = self.db.save_task(phase, None, {"title": "Study"})
        seconds = 0
        start = datetime(2026, 12, 5, 23, 55, tzinfo=self.db._zone).timestamp()
        timer = StudyTimer(self.db, clock=lambda: seconds, wall=lambda: start + seconds)
        timer.start(task, focus_minutes=25)
        seconds = 120
        timer.pause()
        timer.checkpoint()
        seconds = 180
        timer.resume()
        seconds = 1740
        self.assertTrue(timer.tick())
        self.assertEqual(timer.state, "idle")
        self.assertEqual(self.db.row("tasks", task)["status"], "Not Started")
        daily = report(self.db)["seconds_by_day"]
        self.assertEqual(daily["2026-12-05"], 240)
        self.assertEqual(daily["2026-12-06"], 1260)

    def test_backup_restore_and_reset(self):
        phase = self.empty_tree()
        before = self.db.save_task(phase, None, {"title": "Before"})
        path = transfer.backup(self.db, self.root / "snapshot.sqlite3")
        self.db.set_completed(before, True)
        safety_path = transfer.restore(self.db, path)
        self.assertTrue(safety_path.is_file())
        self.assertEqual(self.db.row("tasks", before)["status"], "Not Started")
        with closing(sqlite3.connect(safety_path)) as conn:
            self.assertEqual(conn.execute("SELECT status FROM tasks").fetchone()[0], "Completed")
        malformed = self.root / "malformed.sqlite3"
        malformed.write_text("not a sqlite database", encoding="utf-8")
        with self.assertRaises(ValueError):
            transfer.restore(self.db, malformed)
        self.assertEqual(self.db.row("tasks", before)["title"], "Before")
        self.assertTrue(transfer.reset(self.db).is_file())
        self.assertEqual(len(self.db.tree()[0]), 6)

    def test_roadmap_roundtrip_and_atomic_import(self):
        phase = self.empty_tree()
        task = self.db.save_task(phase, None, {"title": "=Spreadsheet", "recurring": True})
        self.db.set_completed(task, True)
        filename = self.root / "roadmap.json"
        transfer.export_roadmap(self.db, filename)
        self.assertEqual(transfer.import_roadmap(self.db, filename), 1)
        self.assertEqual(report(self.db)["totals"]["Completed"], 2)
        exported = self.root / "tasks.csv"
        transfer.export_tasks(self.db, exported)
        with exported.open(encoding="utf-8-sig", newline="") as file:
            self.assertEqual(next(csv.DictReader(file))["title"], "'=Spreadsheet")
        data = json.loads(filename.read_text(encoding="utf-8"))
        data["phases"].append({"title": "Invalid", "children": [{"title": "", "priority": "Bogus"}]})
        filename.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            transfer.import_roadmap(self.db, filename)
        self.assertEqual(len(self.db.tree()[0]), 2)

    def test_settings_shift_and_editable_project_and_journal(self):
        settings = self.db.settings()
        settings.update(roadmap_start="2026-12-07", roadmap_deadline="2027-01-10",
                        daily_target="360", notifications=False)
        self.db.save_settings(settings, shift=True)
        self.assertEqual(self.db.tree()[0][0]["start_date"], "2026-12-07")
        self.assertEqual(self.db.tree()[0][-1]["due_date"], "2027-01-10")
        self.assertEqual(self.db.settings()["notifications"], "0")
        project = self.db.save_project(PROJECT_FIELDS | {
            "title": "Write-up", "progress": 25, "checklist": '[{"text":"Draft","done":true}]',
        })
        self.assertEqual(self.db.row("projects", project)["progress"], 25)
        journal = self.db.save_journal({
            "title": "Lesson", "day": self.today.isoformat(), "understood": "File hashing", "minutes": 30,
        })
        self.db.save_journal(self.db.row("journal", journal) | {"title": "Practice"}, journal)
        output = self.root / "journal.md"
        transfer.export_journal(self.db, output)
        self.assertIn("Practice", output.read_text(encoding="utf-8"))
        self.assertIn("File hashing", output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
