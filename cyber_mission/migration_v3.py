"""Add ASURA fields while preserving the V1 and V2 records in place."""
import sqlite3
from datetime import datetime
from pathlib import Path

from .migrations import snapshot

SETTINGS = dict(custom_palette="", animations="1", density="Comfortable", startup_page="Dashboard",
                quiet_start="", quiet_end="", automatic_backups="0", backup_retention="7",
                minimize_to_tray="1", track_in_tray="1", default_category="", date_format="ISO")

DDL = """
ALTER TABLE projects ADD COLUMN is_muted INTEGER NOT NULL DEFAULT 0 CHECK(is_muted IN(0,1));
ALTER TABLE projects ADD COLUMN muted_at TEXT NOT NULL DEFAULT '';
ALTER TABLE projects ADD COLUMN mute_reason TEXT NOT NULL DEFAULT '';
ALTER TABLE projects ADD COLUMN reminders_since TEXT NOT NULL DEFAULT '';
ALTER TABLE projects ADD COLUMN archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN(0,1));
ALTER TABLE projects ADD COLUMN category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL;
ALTER TABLE projects ADD COLUMN color TEXT NOT NULL DEFAULT '#FF7139';
ALTER TABLE projects ADD COLUMN icon TEXT NOT NULL DEFAULT '';
ALTER TABLE projects ADD COLUMN priority TEXT NOT NULL DEFAULT 'Medium';
ALTER TABLE projects ADD COLUMN estimate_minutes INTEGER NOT NULL DEFAULT 0;
ALTER TABLE projects ADD COLUMN resources TEXT NOT NULL DEFAULT '';
ALTER TABLE projects ADD COLUMN tags TEXT NOT NULL DEFAULT '';
ALTER TABLE projects ADD COLUMN created_at TEXT NOT NULL DEFAULT '';
ALTER TABLE projects ADD COLUMN updated_at TEXT NOT NULL DEFAULT '';
ALTER TABLE roadmaps ADD COLUMN project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL;
ALTER TABLE phases ADD COLUMN project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL;
ALTER TABLE phases ADD COLUMN estimate_minutes INTEGER NOT NULL DEFAULT 0;
ALTER TABLE phases ADD COLUMN notes TEXT NOT NULL DEFAULT '';
ALTER TABLE journal ADD COLUMN project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL;
ALTER TABLE journal ADD COLUMN task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL;
ALTER TABLE journal ADD COLUMN notes TEXT NOT NULL DEFAULT '';
ALTER TABLE study_sessions ADD COLUMN project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL;
ALTER TABLE study_sessions ADD COLUMN kind TEXT NOT NULL DEFAULT 'Work' CHECK(kind IN('Work','Break'));
ALTER TABLE study_sessions ADD COLUMN started_at TEXT NOT NULL DEFAULT '';
ALTER TABLE study_sessions ADD COLUMN ended_at TEXT NOT NULL DEFAULT '';
ALTER TABLE study_sessions ADD COLUMN note TEXT NOT NULL DEFAULT '';
CREATE INDEX tasks_parent ON tasks(parent_id);
CREATE INDEX projects_visibility ON projects(archived,is_muted,id);
CREATE INDEX study_project ON study_sessions(project_id,day);
CREATE INDEX phases_project ON phases(project_id);
CREATE TABLE weekly_capacity(weekday INTEGER PRIMARY KEY CHECK(weekday BETWEEN 0 AND 6),
 minutes INTEGER NOT NULL CHECK(minutes BETWEEN 0 AND 1440));
CREATE TABLE capacity_overrides(day TEXT PRIMARY KEY, minutes INTEGER NOT NULL CHECK(minutes BETWEEN 0 AND 1440));
CREATE TABLE daily_reviews(day TEXT PRIMARY KEY, reflection TEXT NOT NULL DEFAULT '');
CREATE TABLE project_templates(id INTEGER PRIMARY KEY, title TEXT NOT NULL, content TEXT NOT NULL);
CREATE TABLE project_imports(id INTEGER PRIMARY KEY, project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
 digest TEXT NOT NULL, changes TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE timer_checkpoint(id INTEGER PRIMARY KEY CHECK(id=1), token TEXT NOT NULL, task_id INTEGER,
 project_id INTEGER, category TEXT NOT NULL, kind TEXT NOT NULL, elapsed INTEGER NOT NULL,
 state TEXT NOT NULL, limit_seconds INTEGER NOT NULL, heartbeat REAL NOT NULL, pid INTEGER NOT NULL);
"""
TABLES = ("project_templates", "project_imports", "weekly_capacity", "capacity_overrides",
          "daily_reviews", "timer_checkpoint")

# The closure includes explicit ownership anywhere in the branch, project phases,
# and projects linked to roadmaps. A hidden branch never leaks through a child.
VISIBILITY = """
CREATE VIEW effective_projects AS
WITH RECURSIVE direct(task_id,project_id) AS (
    SELECT id,project_id FROM tasks WHERE project_id IS NOT NULL
    UNION SELECT t.id,p.project_id FROM tasks t JOIN phases p ON p.id=t.phase_id WHERE p.project_id IS NOT NULL
    UNION SELECT t.id,r.project_id FROM tasks t LEFT JOIN phases p ON p.id=t.phase_id
          JOIN roadmaps r ON r.id=COALESCE(t.roadmap_id,p.roadmap_id) WHERE r.project_id IS NOT NULL
), related(task_id,project_id) AS (
    SELECT task_id,project_id FROM direct
    UNION SELECT t.id,r.project_id FROM tasks t JOIN related r ON r.task_id=t.parent_id
)
SELECT task_id,project_id FROM related
"""
HIDDEN = """CREATE VIEW hidden_tasks AS
SELECT e.task_id, max(p.is_muted) AS muted, max(p.archived) AS project_archived,
       max(p.reminders_since) AS reminders_since
FROM effective_projects e JOIN projects p ON p.id=e.project_id
GROUP BY e.task_id HAVING max(p.is_muted) OR max(p.archived) OR max(p.reminders_since)<>''"""


def seed_v3(conn):
    conn.executemany("INSERT OR IGNORE INTO settings VALUES (?,?)", SETTINGS.items())
    roadmap = conn.execute(
        "SELECT r.* FROM roadmaps r JOIN settings s ON s.key='original_roadmap_id' AND r.id=CAST(s.value AS INTEGER)"
    ).fetchone()
    if roadmap and roadmap["project_id"] is None:
        identifier = conn.execute(
            "INSERT INTO projects(title,description,start_date,due_date,icon,position) "
            "VALUES(?,?,?,?,?,(SELECT COALESCE(MAX(position),-1)+1 FROM projects))",
            (roadmap["title"], "Original cybersecurity learning plan", roadmap["start_date"], roadmap["due_date"], "◇"),
        ).lastrowid
        conn.execute("UPDATE roadmaps SET project_id=? WHERE id=?", (identifier, roadmap["id"]))


def migrate_v2(conn, path=None):
    if conn.execute("PRAGMA user_version").fetchone()[0] >= 3:
        return
    if path is not None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        snapshot(conn, Path(path).parent / "backups" / f"before-toodle-schema-{stamp}.sqlite3")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] == 3:
            return
        for statement in DDL.split(";"):
            if statement.strip():
                conn.execute(statement)
        conn.execute(VISIBILITY)
        conn.execute(HIDDEN)
        conn.row_factory = sqlite3.Row
        seed_v3(conn)
        conn.execute(
            """UPDATE study_sessions SET project_id=(SELECT min(e.project_id) FROM effective_projects e
               WHERE e.task_id=study_sessions.task_id) WHERE task_id IS NOT NULL"""
        )
        conn.execute("INSERT INTO schema_migrations VALUES(3,?)", (datetime.now().isoformat(timespec="seconds"),))
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Toodle could not validate database relationships.")
        conn.execute("PRAGMA user_version=3")
