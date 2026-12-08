"""Regression coverage for the V2 migration and everyday planning."""
import json
import sqlite3
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from cyber_mission import reminders, transfer
from cyber_mission.agenda import calendar_items, matches, task_lists
from cyber_mission.groups import group_duplicate, group_save
from cyber_mission.planning import COLORS, countdown, deadline_rules, occurrence_dates, preferred_zone
from cyber_mission.progress import report
from cyber_mission.schema import SCHEMA
from cyber_mission.store import Store


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.zone = preferred_zone("Asia/Colombo")
        self.now = datetime(2026, 12, 6, 10, 0, tzinfo=self.zone)

    def open(self, filename="test.sqlite3"):
        store = Store(self.root / filename, now=lambda: self.now)
        self.addCleanup(store.close)
        return store

    def legacy(self):
        path = self.root / "v1.sqlite3"
        with closing(sqlite3.connect(path)) as conn:
            conn.executescript(SCHEMA)
            settings = dict(initialized="1", display_name="Learner", roadmap_start="2026-12-01",
                            roadmap_deadline="2027-01-04", daily_target="340", theme="Light", font_size="16",
                            default_priority="High", notifications="1", backup_location=str(self.root / "backups"))
            with conn:
                conn.executemany("INSERT INTO settings VALUES (?,?)", settings.items())
                conn.execute("INSERT INTO phases VALUES (7,'Spoken English','Keep',?, ?, 0)",
                             ("2026-12-01", "2026-12-09"))
                conn.execute("""INSERT INTO tasks(id,phase_id,title,position,recurring,due_date)
                                VALUES (18,7,'Practice',0,1,'2026-12-08')""")
                conn.execute("INSERT INTO recurring_completions VALUES (18,'2026-12-03','2026-12-03')")
                conn.execute("INSERT INTO projects(id,title,progress) VALUES (23,'Existing project',67)")
                conn.execute("INSERT INTO journal(id,title,day) VALUES (25,'Existing note','2026-12-03')")
                conn.execute("INSERT INTO study_sessions VALUES (1,18,'2026-12-03',900,'Practice')")
                conn.execute("PRAGMA user_version=1")
        return path

    def test_legacy_migration_backup_and_restart(self):
        self.legacy()
        db = self.open("v1.sqlite3")
        self.assertEqual(db.conn.execute("PRAGMA user_version").fetchone()[0], 4)
        self.assertEqual(len(db.tree()[0]), 1)
        self.assertEqual(db.row("phases", 7)["description"], "Keep")
        self.assertEqual(db.settings()["display_name"], "Learner")
        self.assertEqual(db.settings()["theme"], "Light")
        self.assertEqual(db.row("tasks", 18)["repeat_until"], "2026-12-08")
        self.assertIsNotNone(db.row("tasks", 18)["roadmap_id"])
        self.assertEqual(db._completion_dates()[18], {"2026-12-03": "2026-12-03"})
        self.assertEqual(db.row("projects", 23)["progress"], 67)
        self.assertEqual(db.row("journal", 25)["title"], "Existing note")
        self.assertEqual(db.row("study_sessions", 1)["task_id"], 18)
        path, = (self.root / "backups").glob("before-v2-*.sqlite3")
        with closing(sqlite3.connect(path)) as backup:
            self.assertEqual(backup.execute("PRAGMA user_version").fetchone()[0], 1)
        again = self.open("v1.sqlite3")
        self.assertEqual(len(again.tree()[1]), 1)
        self.assertEqual(len(list(path.parent.glob("before-v2-*.sqlite3"))), 1)
        self.assertFalse(again.rows("PRAGMA foreign_key_check"))

    def test_countdown_boundaries_and_midnight(self):
        cases = {-1: "overdue", 0: "today", 1: "urgent", 3: "urgent", 4: "near",
                 6: "near", 7: "week", 8: "later", 13: "later", 14: "far"}
        for offset, expected in cases.items():
            with self.subTest(offset=offset):
                day = (self.now.date() + timedelta(days=offset)).isoformat()
                result = countdown(day, "", "Not Started", self.now)
                self.assertEqual((result.state, result.color), (expected, COLORS[expected]))
        self.assertEqual(countdown("", "", "Not Started", self.now).state, "none")
        self.assertEqual(countdown("2026-12-02", "", "Completed", self.now).state, "completed")
        self.assertEqual(countdown("2026-12-06", "09:55", "In Progress", self.now).state, "overdue")
        self.assertIn("2h", countdown("2026-12-06", "12:00", "Not Started", self.now).text)
        end_of_day = self.now.replace(hour=23, minute=59)
        self.assertEqual(countdown("2026-12-06", "", "Not Started", end_of_day).state, "today")
        self.assertEqual(countdown("2026-12-06", "", "Not Started", end_of_day + timedelta(minutes=1)).state, "overdue")
        custom = deadline_rules(json.dumps(dict(thresholds=[20, 10, 8, 5], colors=COLORS | {"urgent": "#123456"})))
        self.assertEqual(countdown("2026-12-10", "", "Not Started", self.now, custom).color, "#123456")

    def test_legacy_recurring_fallback_dates_survive_undated_phase(self):
        file = self.legacy()
        with closing(sqlite3.connect(file)) as conn, conn:
            conn.execute("UPDATE phases SET start_date='', due_date='' WHERE id=7")
            conn.execute("UPDATE tasks SET due_date='' WHERE id=18")
        db = self.open("v1.sqlite3")
        task = db.row("tasks", 18)
        self.assertEqual(task["start_date"], "")
        self.assertEqual(task["due_date"], "")
        self.assertEqual(task["repeat_from"], "2026-12-01")
        self.assertEqual(task["repeat_until"], "2027-01-04")
        self.assertEqual(report(db)["totals"]["total"], 35)

    def test_independent_calendar_task_and_dashboard_stats(self):
        db = self.open()
        category = group_save(db, "categories", {"title": "Coursework", "color": "#2244AA"})
        root = db.save_task(None, None, dict(title="Read textbook", category_id=category,
            scheduled_date="2026-12-06", start_date="2026-12-05", due_date="2026-12-08", tags="exam"))
        for day in ("2026-12-05", "2026-12-06", "2026-12-08"):
            entries = calendar_items(db, day, day)[day]
            self.assertIn(root, {row["id"] for row in entries})
        row = next(r for r in task_lists(db)["Today"] if r["id"] == root)
        self.assertTrue(matches(row, query="exam", category=category, now=self.now))
        self.assertFalse(matches(row, project=99, now=self.now))
        child = db.save_task(None, root, {"title": "Review chapter"})
        self.assertEqual(report(db)["breakdown"]["category"]["Coursework"]["total"], 1)
        db.set_completed(child, True)
        self.assertEqual(db.row("tasks", root)["status"], "Completed")
        db.archive_task(root)
        self.assertNotIn(root, {row["id"] for row in task_lists(db)["Active"]})
        self.assertEqual(report(db)["breakdown"]["category"]["Coursework"]["Completed"], 1)
        db.archive_task(root, False)
        db.set_completed(child, False)
        self.assertEqual(db.row("tasks", root)["status"], "In Progress")
        self.assertEqual([r["event"] for r in db.rows("SELECT event FROM completion_history WHERE task_id=? ORDER BY id",
                                                     (child,))], ["Completed", "Reopened"])
        self.assertEqual(self.open().row("tasks", child)["parent_id"], root)

    def test_recurrence_patterns_and_rescheduled_occurrence(self):
        patterns = {"Weekdays": ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"],
                    "Weekly": ["2026-12-06", "2026-12-13"],
                    "Days:0,4": ["2026-12-07", "2026-12-11"],
                    "Every:3": ["2026-12-06", "2026-12-09", "2026-12-12"]}
        for pattern, expected in patterns.items():
            self.assertEqual(list(occurrence_dates({"recurrence_rule": pattern}, "2026-12-06", "2026-12-13")),
                             expected)
        self.assertEqual(list(occurrence_dates({"recurrence_rule": "Monthly"}, "2027-01-31", "2027-03-31")),
                         ["2027-01-31", "2027-02-28", "2027-03-31"])
        db = self.open()
        series = db.save_task(None, None, dict(title="Weekly practice", recurring=1, recurrence_rule="Weekly",
                                             start_date="2026-12-06"))
        db.save_occurrence(series, "2026-12-13", dict(title="Practice at home",
                                                     due_date="2026-12-14", scheduled_date="2026-12-14"))
        db.set_completed(series, True, "2026-12-06")
        items = calendar_items(db, "2026-12-14", "2026-12-14")["2026-12-14"]
        item = next(row for row in items if row["id"] == series)
        self.assertEqual((item["title"], item["occurrence"], item["status"]),
                         ("Practice at home", "2026-12-13", "Not Started"))
        original = calendar_items(db, "2026-12-13", "2026-12-13").get("2026-12-13", [])
        self.assertNotIn(series, {row["id"] for row in original})
        db.set_completed(series, True, item["occurrence"])
        self.assertEqual(len(db._completion_dates()[series]), 2)
        self.assertEqual(db.row("tasks", series)["status"], "In Progress")

    def test_reminder_deduplication_and_snooze(self):
        db = self.open()
        task = db.save_task(None, None, dict(title="Assignment", due_date="2026-12-06",
            reminder_text="0 @ 09:00\n0 @ 09:00\n2026-12-06 09:30"))
        two = reminders.process(db)
        self.assertEqual(len(two), 2)
        self.assertEqual(reminders.process(db), [])
        reminders.change_notification(db, two[0]["id"], 10)
        self.now += timedelta(minutes=10)
        self.assertEqual(reminders.process(db)[0]["id"], two[0]["id"])
        db.set_completed(task, True)
        self.assertEqual(reminders.center_entries(db), [])

    def test_v1_restore_and_workspace_json_roundtrip(self):
        old = self.legacy()
        db = self.open()
        self.assertTrue(transfer.restore(db, old).is_file())
        category = group_save(db, "categories", {"title": "Homework"})
        copy = group_duplicate(db, "categories", category)
        task = db.save_task(None, None, dict(title="Assignment", category_id=copy, due_date="2026-12-07",
                                             reminder_text="1 @ 09:00"))
        db.set_completed(task, True)
        db.add_sessions(task, {"2026-12-06": 60})
        output = self.root / "workspace.json"
        transfer.export_workspace(db, output)
        db.archive_task(task)
        self.assertTrue(transfer.import_workspace(db, output).is_file())
        self.assertFalse(db.row("tasks", task)["archived"])
        self.assertEqual(db.row("tasks", task)["status"], "Completed")
        self.assertIn("1 @ 09:00", reminders.reminder_text(db, task))
        self.assertEqual(len(db.rows("SELECT * FROM study_sessions WHERE task_id=?", (task,))), 1)
        with self.assertRaisesRegex(ValueError, "already"):
            transfer.import_workspace(db, output)
