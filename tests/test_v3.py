"""ASURA visibility, portable projects, work capacity and timer regressions."""
import csv
import json
import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cyber_mission.agenda import calendar_items, instances, task_lists
from cyber_mission.agenda_exports import export_agenda
from cyber_mission.migrations import migrate_v1, snapshot
from cyber_mission.planning import preferred_zone
from cyber_mission.progress import report
from cyber_mission.project_io import (
    HEADERS, blank_project, import_project, markdown_project, project_document, read_project, undo_import, validated,
)
from cyber_mission.reminders import center_entries, process
from cyber_mission.schema import SCHEMA
from cyber_mission.series import split_series
from cyber_mission.store import Store
from cyber_mission.timer import StudyTimer
from cyber_mission.undo import apply_change, read_branch
from cyber_mission.visibility import hidden_ids, planned_blocks, set_muted
from cyber_mission.work import daily_target, save_manual, save_week, set_override, time_totals, week_target


class AsuraTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.zone = preferred_zone("Asia/Colombo")
        self.now = datetime(2026,12,7,10,30,tzinfo=self.zone)
        self.store = self.open(self.root / "asura.sqlite3")

    def test_project_deletion_archives_only_exclusive_tasks(self):
        store = self.store
        project = store.save_project({"title": "Delete this project"})
        other = store.save_project({"title": "Keep this project"})
        with store.conn:
            roadmap = store._insert("roadmaps", {"title": "Shared roadmap", "project_id": other})
        owned = store.save_task(None, None, {"title": "Owned", "project_id": project})
        shared = store.save_task(None, None, {"title": "Shared", "project_id": project, "roadmap_id": roadmap})
        standalone = store.save_task(None, None, {"title": "Standalone"})
        total = report(store, active=True)["totals"]["total"]
        store.delete("projects", project, archive_project_tasks=True)
        self.assertEqual(report(store, active=True)["totals"]["total"], total - 1)
        self.assertEqual(store.row("tasks", owned)["archived"], 1)
        self.assertEqual(store.row("tasks", shared)["archived"], 0)
        self.assertEqual(store.row("tasks", standalone)["archived"], 0)

    def open(self, path):
        store = Store(path, now=lambda:self.now)
        self.addCleanup(store.close)
        return store

    def project(self):
        return self.store.save_project({"title": "Portfolio work"})

    def task(self, title, project=None, parent=None, **extra):
        return self.store.save_task(None,parent,dict(title=title,project_id=project,**extra))

    def test_mute_controls_views_and_keeps_history(self):
        db = self.store
        project = self.project()
        root = self.task("Plan", project)
        child = self.task("Due work", None, root, due_date="2026-12-06", scheduled_date="2026-12-07")
        future = self.task("Next check", project, due_date="2026-12-08")
        alone = self.task("Independent", due_date="2026-12-07")
        db.add_sessions(child, {"2026-12-07":600})
        with db.conn:
            db._insert("planned_study", dict(task_id=child,title="Work block",day="2026-12-07",minutes=30))
        prior = db.row("tasks",child)
        self.assertIn(child,{r["id"] for r in task_lists(db)["Overdue"]})
        set_muted(db,project,True,"Other priorities")
        for key in ("Today","Active","Upcoming","Overdue","Critical"):
            found = {r["id"] for r in task_lists(db)[key]}
            self.assertFalse(found & {root,child,future})
        self.assertIn(alone,{r["id"] for r in task_lists(db)["Today"]})
        self.assertFalse({child,future} & {r["id"] for rows in calendar_items(db,"2026-12-01","2026-12-31").values() for r in rows})
        self.assertEqual(planned_blocks(db,"2026-12-01","2026-12-31"),[])
        self.assertEqual(db.row("tasks",child),prior)
        self.assertEqual(report(db,active=True)["seconds_by_day"]["2026-12-07"],0)
        self.assertEqual(report(db)["seconds_by_day"]["2026-12-07"],600)
        self.assertIn(child,{r["id"] for r in instances(db,history=True)})
        new = self.task("Imported later",project)
        again = self.open(db.path)
        self.assertTrue({child,new}.issubset(hidden_ids(again)))
        output = self.root / "agenda.csv"
        export_agenda(db,output)
        self.assertNotIn("Due work",output.read_text(encoding="utf-8-sig"))
        self.now += timedelta(days=3)
        set_muted(db,project,False)
        self.assertTrue({child,future}.issubset({r["id"] for r in task_lists(db)["Overdue"]}))
        self.assertEqual(db.row("tasks",child)["due_date"],"2026-12-06")

    def test_seeded_roadmap_mute_and_reminder_catchup(self):
        db=self.store
        roadmap=db.rows("SELECT project_id FROM roadmaps")[0]["project_id"]
        set_muted(db,roadmap,True)
        self.assertEqual(len(hidden_ids(db)),len(db.tree()[1]))
        p=self.project()
        task=self.task("Reminder",p,due_date="2026-12-10",reminder_text=
                       "2026-12-07 09:00\n2026-12-09 09:00")
        set_muted(db,p,True)
        self.assertEqual(process(db),[])
        self.assertEqual(center_entries(db),[])
        self.now += timedelta(days=1)
        set_muted(db,p,False)
        self.assertEqual(process(db),[])
        self.now += timedelta(days=1)
        self.assertEqual([row["task_id"] for row in process(db)],[task])
        self.assertEqual(process(db),[])

    def test_v2_migration_backups_preserve_v2_record_ids(self):
        path=self.root/"v2.sqlite3"
        with closing(sqlite3.connect(path)) as legacy:
            legacy.executescript(SCHEMA)
            with legacy:
                legacy.executemany("INSERT INTO settings VALUES(?,?)", (
                    ("initialized","1"),("roadmap_start","2026-12-01"),("roadmap_deadline","2027-01-04"),
                    ("backup_location",str(self.root/"backups")),
                ))
                legacy.execute("INSERT INTO phases(id,title,position) VALUES(7,'Week one',0)")
                legacy.execute("INSERT INTO tasks(id,title,phase_id,position) VALUES(33,'Keep me',7,0)")
                legacy.execute("INSERT INTO projects(id,title,progress) VALUES(5,'Existing',45)")
                legacy.execute("PRAGMA user_version=1")
            migrate_v1(legacy)
        db=self.open(path)
        self.assertEqual(db.conn.execute("PRAGMA user_version").fetchone()[0],4)
        self.assertEqual(db.row("tasks",33)["title"],"Keep me")
        self.assertEqual(db.row("projects",5)["progress"],45)
        with closing(sqlite3.connect(next((self.root/"backups").glob("before-toodle-schema-*.sqlite3")))) as old:
            self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0],2)
        self.assertFalse(db.rows("PRAGMA foreign_key_check"))

    def test_excel_csv_json_and_text_import_parse(self):
        from openpyxl import Workbook

        book=Workbook()
        sheet=book.active
        sheet.append(HEADERS)
        sheet.append(["Portfolio","Design","Review","Choose colors","",None,datetime(2026,12,15),None,15])
        other=book.create_sheet("Build")
        other.append(HEADERS)
        other.append(["Portfolio","Build","Review","Write tests"])
        path=self.root/"project.xlsx"
        book.save(path)
        data, counts, _=validated(read_project(path))
        self.assertEqual(counts["main"],2)
        self.assertEqual(data["phases"][0]["tasks"][0]["children"][0]["due_date"],"2026-12-15")
        csv_path=self.root/"project.csv"
        with csv_path.open("w",encoding="utf-8",newline="") as output:
            writer=csv.writer(output,delimiter=";")
            writer.writerow(["Stage","Work","Step","Description"])
            writer.writerow(["Study","Read","Practice","quoted; text"])
        doc=read_project(csv_path,delimiter=";",title="Demo",
                         mapping={"Stage":"Phase","Work":"Main Task","Step":"Subtask"})
        self.assertEqual(doc["phases"][0]["tasks"][0]["children"][0]["description"],"quoted; text")
        json_path=self.root/"project.json"
        json_path.write_text(json.dumps(doc),encoding="utf-8")
        self.assertEqual(validated(read_project(json_path))[1]["subtasks"],1)
        parsed=markdown_project("# Study\n## Linux\n### Commands\n- [x] Practice | estimate: 20m\n  - [ ] Review")
        self.assertEqual(validated(parsed)[1]["completed"],1)
        self.assertEqual(validated(parsed)[1]["subtasks"],2)
        with self.assertRaises(ValueError):
            markdown_project("### Missing phase\n- [ ] Task")

    def test_preview_validation_duplicate_and_transactional_undo(self):
        db=self.store
        outline=markdown_project("# Study\n## Week 1\n### Learning\n- [x] Read | due: 2026-12-22")
        project,count,_=import_project(db,outline)
        self.assertEqual(count,2)
        with self.assertRaisesRegex(ValueError,"already imported"):
            import_project(db,outline)
        self.assertEqual(project_document(db,project)["phases"][0]["tasks"][0]["children"][0]["status"],"Completed")
        self.assertEqual(undo_import(db),project)
        self.assertFalse(db.rows("SELECT id FROM projects WHERE id=?",(project,)))
        bad=markdown_project("# Invalid\n## Phase\n### Main\n- [ ] Foo | due: 2026-02-31")
        with self.assertRaises(ValueError):
            import_project(db,bad)
        failure=blank_project("Rollback") | {"tasks":[{"title":"First"},{"title":"Second","sessions":[{}]}]}
        with self.assertRaises(sqlite3.IntegrityError):
            import_project(db,failure)
        self.assertFalse(db.rows("SELECT id FROM projects WHERE title='Rollback'"))
        self.assertFalse(db.rows("SELECT id FROM tasks WHERE title='First'"))

    def test_timer_lock_pause_separate_break_and_recovery(self):
        db=self.store
        seconds=0
        start=self.now.timestamp()
        first=StudyTimer(db,clock=lambda:seconds,wall=lambda:start+seconds)
        second=StudyTimer(db,clock=lambda:seconds,wall=lambda:start+seconds)
        p=self.project()
        first.start(project_id=p)
        with self.assertRaisesRegex(ValueError,"already active"):
            second.start()
        seconds=60
        first.pause()
        seconds=180
        first.resume()
        seconds=240
        first.checkpoint()
        with db.conn:
            db.conn.execute("UPDATE timer_checkpoint SET pid=2147483647")
        another=StudyTimer(self.open(db.path))
        self.assertEqual(another.recovery()["elapsed"],120)
        self.assertEqual(another.recover(False),120)
        second.start(kind="Break")
        seconds=270
        second.stop()
        _, work, rest=time_totals(db,"2026-12-07","2026-12-07")
        self.assertEqual((work,rest),(120,30))

    def test_work_capacity_manual_and_midnight(self):
        db=self.store
        save_week(db,["2:00",90,0,60,60,0,0])
        self.assertEqual(week_target(db,self.now.date()),330)
        set_override(db,"2026-12-07",0)
        self.assertEqual(daily_target(db,"2026-12-07"),0)
        self.assertEqual(week_target(db,self.now.date()),210)
        save_manual(db,dict(day="2026-12-06",clock="23:50",minutes=20,kind="Work"))
        self.assertEqual(time_totals(db,"2026-12-06","2026-12-06")[1],600)
        self.assertEqual(time_totals(db,"2026-12-07","2026-12-07")[1],600)
        with self.assertRaisesRegex(ValueError,"overlaps"):
            save_manual(db,dict(day="2026-12-07",clock="00:05",minutes=10,kind="Break"))

    def test_task_undo_restores_completion_and_keeps_unrelated_time(self):
        task=self.task("Reversible")
        before=read_branch(self.store,task)
        self.store.set_completed(task,True)
        after=read_branch(self.store,task)
        self.store.add_sessions(task,{"2026-12-07":60})
        apply_change(self.store,after,before)
        self.assertEqual(self.store.row("tasks",task)["status"],"Not Started")
        apply_change(self.store,before,after)
        self.assertEqual(self.store.row("tasks",task)["status"],"Completed")
        self.assertEqual(time_totals(self.store,"2026-12-07","2026-12-07")[1],60)

    def test_editing_future_occurrences_preserves_existing_records(self):
        series = self.task("English", recurring=1, recurrence_rule="Daily", start_date="2026-12-07",
                           repeat_until="2026-12-14")
        self.store.set_completed(series,True,"2026-12-07")
        self.store.set_completed(series,True,"2026-12-09")
        new = split_series(self.store,series,"2026-12-09",{"title":"Practice speaking","recurrence_rule":"Daily"})
        self.assertEqual(self.store.row("tasks",series)["repeat_until"],"2026-12-08")
        self.assertEqual(self.store.row("tasks",new)["start_date"],"2026-12-09")
        dates=self.store._completion_dates()
        self.assertEqual(set(dates[series]),{"2026-12-07"})
        self.assertEqual(set(dates[new]),{"2026-12-09"})
