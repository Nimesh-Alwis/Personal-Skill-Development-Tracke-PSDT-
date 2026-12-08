"""Integration coverage for roadmap storage, synchronization, and portable files."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cyber_mission.desktop_api import DesktopAPI
from cyber_mission.roadmap_files import example, write_export
from cyber_mission.roadmap_import import clean_document, from_table, read_source
from cyber_mission.store import Store


class RoadmapTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "workspace.sqlite3"
        db = Store(self.path, seed_demo=False)
        db.close()
        self.api = DesktopAPI(self.path)
        self.addCleanup(lambda: self.api._close())

    def call(self, operation, **values):
        reply = self.api.call(operation, values)
        self.assertIn("data", reply, reply)
        return reply["data"]

    def error(self, operation, **values):
        reply = self.api.call(operation, values)
        self.assertIn("error", reply, reply)
        return reply["error"]

    def create(self, **values):
        return self.call("roadmap_command", action="create", values=values)

    def graph(self, roadmap):
        return self.call("roadmap_graph", identifier=roadmap)

    def test_project_views_share_task_ids_and_calendar_completion(self):
        project = self.call("save_project", values={"title": "Existing project"})
        first = self.create(project_id=project)
        phase = self.call("roadmap", phase=True, values={"title": "Research", "project_id": project})
        today = self.call("workspace")["today"]
        parent = self.call("save_task", values={"title": "Review", "phase_id": phase})
        child = self.call("save_task", values={"title": "Read", "phase_id": phase, "parent_id": parent, "due_date": today})
        second = self.create(project_id=project, title="Different canvas")
        self.assertEqual({n["id"] for n in self.graph(first)["nodes"]}, {"root", f"p{phase}", f"t{parent}", f"t{child}"})
        self.assertEqual(self.graph(second)["nodes"][0]["total"], 1)
        token = self.call("roadmap_task_change", identifier=child, done=True)
        self.assertEqual(self.graph(second)["nodes"][0]["completed"], 1)
        self.assertEqual(self.call("workspace")["projects"][0]["progress"], 100)
        calendar = self.call("calendar", first=today, last=today)
        self.assertEqual(calendar["days"][today][0]["status"], "Completed")
        self.call("save_task", identifier=child, values={"title": "Read revised draft"})
        self.call("roadmap_replay", token=token)
        graph = self.graph(first)
        self.assertFalse(graph["nodes"][0]["completed"])
        self.assertEqual(next(n for n in graph["nodes"] if n["id"] == f"t{child}")["record"]["title"], "Read revised draft")
        self.call("roadmap_replay", token=token, redo=True)
        self.call("project", action="mute", identifier=project)
        self.assertTrue(self.call("workspace")["roadmaps"][0]["muted"])
        self.assertFalse(self.call("calendar", first=today, last=today)["days"])
        self.assertEqual(self.graph(second)["nodes"][-1]["record"]["due_date"], today)
        self.call("project", action="mute", identifier=project)
        self.assertEqual(self.call("calendar", first=today, last=today)["days"][today][0]["id"], child)

    def test_json_canvas_versions_restart_and_isolate_layouts(self):
        view = self.create(title="Standalone")
        self.assertIsNone(self.graph(view)["roadmap"]["project_id"])
        state = {"positions": {"tree": {"root": {"x": -260, "y": 170}}, "mind": {"root": {"x": 80, "y": 10}}},
                 "preferences": {"layout": "mind", "snap": True}, "collapsed": ["root"],
                 "viewport": {"x": 14, "y": 112, "zoom": 0.7}, "styles": {"root": {"locked": True}}}
        self.assertEqual(self.call("roadmap_canvas", identifier=view, state=state, revision=0), 1)
        self.assertIn("another view", self.error("roadmap_canvas", identifier=view, state={}, revision=0))
        self.api._close()
        self.api = DesktopAPI(self.path)
        restored = self.graph(view)
        self.assertEqual(restored["state"]["positions"], state["positions"])
        self.assertEqual(restored["state"]["viewport"], state["viewport"])
        self.assertEqual(restored["revision"], 1)

    def test_format_examples_validated_and_confirmed_atomically(self):
        for extension in ("md", "txt", "json", "csv", "xlsx"):
            with self.subTest(extension=extension):
                result = read_source(f"example.{extension}", example(extension))
                doc = result.get("document") or from_table(result["table"], {})
                _, counts, _ = clean_document(doc)
                self.assertEqual(counts["completed"], 1)
                self.assertEqual(counts["pending"], 1)
        doc = self.call("roadmap_parse", outline="# Study plan\n## Sources\n### Research\n- [ ] Search literature")["document"]
        self.assertEqual(self.call("workspace")["roadmaps"], [])
        broken = json.loads(json.dumps(doc))
        broken["nodes"][-1]["due_date"] = "2026-02-30"
        self.assertIn("due date", self.error("roadmap_import", document=broken, target="project").lower())
        self.assertEqual(self.call("workspace")["projects"], [])
        view = self.call("roadmap_import", document=doc, target="project")
        project = self.graph(view)["roadmap"]["project_id"]
        self.assertIsNotNone(project)
        self.assertIn("already imported", self.error("roadmap_import", document=doc, target="project"))
        self.assertEqual(self.call("roadmap_import", document=doc, target="merge", existing=project), view)
        self.assertEqual(len(self.graph(view)["nodes"]), 4)
        mapped = from_table({"headers": ["Plan", "Stage", "Action", "Hours"],
                             "rows": [["Mapped", "Stage one", "Action one", "1.5"]]},
                            {"0": "Project", "1": "Phase", "2": "Main Task", "3": "Estimated Hours"})
        self.assertEqual(clean_document(mapped)[0]["nodes"][-1]["estimate_minutes"], 90)
        indented = self.call("roadmap_parse", outline="Study plan\n  Foundation\n    Learn basics\n      [x] Read notes")["document"]
        self.assertEqual(clean_document(indented)[1], {"phases":1,"main":1,"subtasks":1,"completed":1,"dependencies":0})

    def test_merge_rolls_back_rows_on_combined_dependency_cycle(self):
        project = self.call("save_project", values={"title":"Sequence"})
        view = self.create(project_id=project)
        a = self.call("save_task", values={"title":"First", "project_id":project})
        b = self.call("save_task", values={"title":"Second", "project_id":project})
        self.call("roadmap_command", action="dependency", identifier=view, values={"source":f"t{a}", "target":f"t{b}"})
        doc = {"format":"toodle-roadmap", "version":1, "nodes":[
            {"id":"root", "type":"project", "parent":None, "title":"Sequence"},
            *({"id":key, "type":"task", "parent":"root", "title":title}
              for key,title in (("a","First"),("b","Second"),("c","Should roll back"))),
        ], "dependencies":[{"source":"b", "target":"a"}]}
        self.assertIn("cycle", self.error("roadmap_import", document=doc, target="merge", existing=project))
        self.assertEqual(len(self.graph(view)["nodes"]),3)

    def test_dependencies_are_shared_enforced_and_cycle_checked(self):
        project = self.call("save_project", values={"title": "Sequence"})
        view = self.create(project_id=project)
        other = self.create(project_id=project)
        a,b,c = [self.call("save_task", values={"title": name, "project_id": project}) for name in ("First","Second","Third")]
        dep = lambda a,b: dict(source=f"t{a}", target=f"t{b}", kind="FS", enforce=True)
        for i,j in ((a,b),(b,c)):
            self.call("roadmap_command", action="dependency", identifier=view, values=dep(i,j))
        self.assertIn("cycle", self.error("roadmap_command", action="dependency", identifier=view, values=dep(c,a)))
        self.assertEqual(len(self.graph(other)["dependencies"]), 2)
        self.assertIn("blocked by", self.error("task", action="complete", identifier=b, done=True))
        self.assertIn("blocked by", self.error("timer", action="start", task_id=b))
        self.call("task", action="complete", identifier=a, done=True)
        self.assertFalse(next(n for n in self.graph(view)["nodes"] if n["id"] == f"t{b}")["blocked"])
        self.call("timer", action="start", task_id=b)
        self.assertEqual(self.call("timer", action="pause")["state"], "paused")
        self.assertEqual(self.call("timer", action="resume")["state"], "running")
        self.assertEqual(self.call("timer", action="stop")["state"], "idle")
        self.call("roadmap_task_change", identifier=b, values={"status": "Blocked"})
        self.assertTrue(next(n for n in self.graph(view)["nodes"] if n["id"] == f"t{b}")["record"]["roadmap_blocked"])
        self.call("roadmap_command", action="dependency", identifier=other, values=dep(a,b)|{"remove":True})
        self.assertEqual(len(self.graph(view)["dependencies"]), 1)

    def test_undo_node_creation_removes_shared_task_and_redo_restores_id(self):
        project = self.call("save_project", values={"title":"Undo project"})
        view = self.create(project_id=project)
        other = self.create(project_id=project)
        added = self.call("roadmap_command", action="create_node", identifier=view,
                          values={"parent":"root", "phase":False, "title":"New shared task"})
        self.assertIn(added["key"], {n["id"] for n in self.graph(other)["nodes"]})
        self.call("roadmap_replay_creation", token=added["token"])
        self.assertNotIn(added["key"], {n["id"] for n in self.graph(other)["nodes"]})
        self.call("roadmap_replay_creation", token=added["token"], redo=True)
        self.assertIn(added["key"], {n["id"] for n in self.graph(other)["nodes"]})
        self.call("save_task", identifier=int(added["key"][1:]), values={"title":"A later edit"})
        self.assertIn("changed", self.error("roadmap_replay_creation", token=added["token"]))

    def test_backup_and_export_keep_roadmap_data(self):
        view = self.create(title="Backup check")
        self.call("roadmap_canvas", identifier=view, state={"preferences":{"minimap":False}}, revision=0)
        self.call("roadmap_command", action="archive", identifier=view, values={"archived":True})
        snapshot = self.folder / "workspace.json"
        from cyber_mission.transfer import export_workspace, import_workspace
        with closing(Store(self.path)) as db:
            export_workspace(db, snapshot)
        with closing(Store(self.folder / "restored.sqlite3", seed_demo=False)) as db:
            import_workspace(db, snapshot)
            self.assertEqual(db.conn.execute("SELECT archived FROM roadmap_canvases").fetchone()[0], 1)
        with self.assertRaisesRegex(ValueError, "unsupported"):
            write_export(self.folder / "unsafe.svg", "svg", '<svg xmlns="http://www.w3.org/2000/svg"><script /></svg>')
        svg = '<svg xmlns="http://www.w3.org/2000/svg"><rect width="10" height="10"/></svg>'
        output = self.folder / "roadmap.svg"
        write_export(output, "svg", svg)
        self.assertEqual(output.read_text(), svg)
        self.assertFalse(list(self.folder.glob("*.tmp")))

    def test_migrate_version_three_creates_recovery_snapshot(self):
        legacy = self.folder / "v3.sqlite3"
        with closing(Store(legacy, seed_demo=False)) as db:
            saved = db.save_task(None,None,{"title":"Original task"})
            with db.conn:
                for table in ("task_dependencies","roadmap_canvases","roadmap_templates"):
                    db.conn.execute(f"DROP TABLE {table}")
                db.conn.execute("ALTER TABLE tasks DROP COLUMN roadmap_blocked")
                db.conn.execute("DELETE FROM schema_migrations WHERE version=4")
                db.conn.execute("PRAGMA user_version=3")
        with closing(Store(legacy)) as db:
            self.assertEqual(db.row("tasks", saved)["title"], "Original task")
            self.assertEqual(db.conn.execute("PRAGMA user_version").fetchone()[0], 4)
        path, = (self.folder / "backups").glob("before-roadmaps-v4-*.sqlite3")
        with closing(sqlite3.connect(path)) as backup:
            self.assertEqual(backup.execute("PRAGMA user_version").fetchone()[0], 3)
