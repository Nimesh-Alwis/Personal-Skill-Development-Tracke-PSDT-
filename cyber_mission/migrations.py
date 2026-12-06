"""Database migration and consistent SQLite snapshots."""
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .schema import SCHEMA

CATEGORIES = (
    ("Cyber Security", "◆", "#0891B2"), ("University", "▣", "#6366F1"),
    ("Research", "◈", "#A855F7"), ("Projects", "▦", "#0EA5E9"), ("Career", "■", "#EC4899"),
    ("English", "●", "#8B5CF6"), ("Certifications", "✦", "#14B8A6"),
    ("Personal", "◉", "#DB2777"), ("Daily Routine", "◷", "#0284C7"), ("Other", "○", "#64748B"),
)
SETTINGS = dict(timezone="Asia/Colombo", desktop_reminders="1", tray="0", start_with_windows="0",
                background_reminders="0", deadline_rules="", dashboard_sections="", original_roadmap_id="")
DDL = """
CREATE TABLE categories (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL COLLATE NOCASE UNIQUE,
 icon TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '#64748B',
 description TEXT NOT NULL DEFAULT '', archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN(0,1)),
 position INTEGER NOT NULL DEFAULT 0, due_date TEXT NOT NULL DEFAULT ''
);
CREATE TABLE roadmaps (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
 start_date TEXT NOT NULL DEFAULT '', due_date TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0
);
ALTER TABLE phases ADD COLUMN roadmap_id INTEGER REFERENCES roadmaps(id) ON DELETE CASCADE;
ALTER TABLE projects ADD COLUMN position INTEGER NOT NULL DEFAULT 0;
CREATE TABLE occurrence_edits (
 task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 occurrence_date TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', scheduled_date TEXT NOT NULL DEFAULT '',
 due_date TEXT NOT NULL DEFAULT '', due_time TEXT NOT NULL DEFAULT '',
 cancelled INTEGER NOT NULL DEFAULT 0 CHECK(cancelled IN(0,1)),
 PRIMARY KEY(task_id,occurrence_date)
);
CREATE TABLE completion_history (
 id INTEGER PRIMARY KEY, task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
 title TEXT NOT NULL, occurrence_date TEXT NOT NULL DEFAULT '', event TEXT NOT NULL,
 recorded_at TEXT NOT NULL, due_date TEXT NOT NULL DEFAULT '', due_time TEXT NOT NULL DEFAULT ''
);
CREATE TABLE reminders (
 id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 days_before INTEGER, at TEXT NOT NULL DEFAULT '', clock TEXT NOT NULL DEFAULT '09:00',
 UNIQUE(task_id,days_before,clock), CHECK(days_before IS NOT NULL OR at<>'')
);
CREATE UNIQUE INDEX reminders_custom ON reminders(task_id,at) WHERE days_before IS NULL;
CREATE TABLE notifications (
 id INTEGER PRIMARY KEY, reminder_id INTEGER NOT NULL REFERENCES reminders(id) ON DELETE CASCADE,
 occurrence_date TEXT NOT NULL DEFAULT '', fire_at TEXT NOT NULL, snoozed_until TEXT NOT NULL DEFAULT '',
 notified_at TEXT NOT NULL DEFAULT '',
 state TEXT NOT NULL DEFAULT 'New' CHECK(state IN('New','Snoozed','Dismissed')),
 UNIQUE(reminder_id,occurrence_date,fire_at)
);
CREATE TABLE planned_study (
 id INTEGER PRIMARY KEY, task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
 title TEXT NOT NULL, day TEXT NOT NULL, clock TEXT NOT NULL DEFAULT '', minutes INTEGER NOT NULL CHECK(minutes>0)
);
CREATE TABLE day_order (
 day TEXT NOT NULL, task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 occurrence_date TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL,
 PRIMARY KEY(day,task_id,occurrence_date)
);
CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE TABLE imports (digest TEXT PRIMARY KEY);
"""
TASK_ADDITIONS = """
 category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
 project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
 roadmap_id INTEGER REFERENCES roadmaps(id) ON DELETE CASCADE,
 scheduled_date TEXT NOT NULL DEFAULT '', due_time TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT '',
 recurrence_rule TEXT NOT NULL DEFAULT '', repeat_until TEXT NOT NULL DEFAULT '',
 repeat_from TEXT NOT NULL DEFAULT '', archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN(0,1)),
 daily_priority INTEGER NOT NULL DEFAULT 0 CHECK(daily_priority IN(0,1))
"""


def snapshot(conn, destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, suffix=".sqlite3", delete=False) as file:
        staging = Path(file.name)
    try:
        with closing(sqlite3.connect(staging)) as copy:
            conn.backup(copy)
        os.replace(staging, destination)
    finally:
        staging.unlink(missing_ok=True)
    return destination


def seed_metadata(conn, *, seed_roadmap=True):
    conn.executemany("INSERT OR IGNORE INTO settings VALUES (?,?)", SETTINGS.items())
    conn.executemany("INSERT OR IGNORE INTO categories(title,icon,color,position) VALUES (?,?,?,?)",
                     ((*item, index) for index, item in enumerate(CATEGORIES)))
    settings = dict(conn.execute("SELECT key,value FROM settings"))
    if seed_roadmap and settings.get("roadmap_start") and not conn.execute("SELECT 1 FROM roadmaps LIMIT 1").fetchone():
        identifier = conn.execute(
            "INSERT INTO roadmaps(title,start_date,due_date) VALUES (?,?,?)",
            ("Five-week cybersecurity roadmap", settings["roadmap_start"], settings["roadmap_deadline"]),
        ).lastrowid
        conn.execute("UPDATE phases SET roadmap_id=? WHERE roadmap_id IS NULL", (identifier,))
        conn.execute("UPDATE settings SET value=? WHERE key='original_roadmap_id'", (str(identifier),))


def migrate_v1(conn, path=None, *, seed_roadmap=True):
    if path is not None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        snapshot(conn, Path(path).parent / "backups" / f"before-v2-{stamp}.sqlite3")
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("PRAGMA user_version").fetchone()[0] == 2:
                return
            columns = ", ".join(row[1] for row in conn.execute("PRAGMA table_info(tasks)"))
            sequence = conn.execute("SELECT seq FROM sqlite_sequence WHERE name='tasks'").fetchone()
            for statement in DDL.split(";"):
                if statement.strip():
                    conn.execute(statement)
            definition = SCHEMA.split("CREATE TABLE IF NOT EXISTS tasks (", 1)[1].split(");", 1)[0]
            definition = definition.replace("phase_id INTEGER NOT NULL", "phase_id INTEGER")
            conn.execute(f"CREATE TABLE tasks_new ({definition}, {TASK_ADDITIONS})")
            conn.execute(f"INSERT INTO tasks_new ({columns}) SELECT {columns} FROM tasks")
            conn.execute("DROP TABLE tasks")
            conn.execute("ALTER TABLE tasks_new RENAME TO tasks")
            if sequence:
                conn.execute("UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name='tasks'", (sequence[0],))
            conn.execute("CREATE INDEX tasks_tree ON tasks(phase_id,parent_id,position)")
            for column in ("due_date", "scheduled_date", "status", "category_id", "project_id", "roadmap_id"):
                conn.execute(f"CREATE INDEX tasks_{column} ON tasks({column})")
            seed_metadata(conn, seed_roadmap=seed_roadmap)
            settings = dict(conn.execute("SELECT key,value FROM settings"))
            conn.execute(
                """UPDATE tasks SET recurrence_rule=CASE WHEN recurring=1 THEN 'Daily' ELSE '' END,
                   repeat_until=CASE WHEN recurring=1 THEN COALESCE(NULLIF(due_date,''),
                       CASE WHEN (SELECT due_date FROM phases WHERE phases.id=tasks.phase_id)=''
                            THEN ? ELSE '' END) ELSE '' END,
                   repeat_from=CASE WHEN recurring=1 AND start_date='' AND
                       (SELECT start_date FROM phases WHERE phases.id=tasks.phase_id)=''
                       THEN ? ELSE '' END,
                   roadmap_id=(SELECT roadmap_id FROM phases WHERE phases.id=tasks.phase_id),
                   category_id=(SELECT id FROM categories WHERE title=CASE WHEN
                       (SELECT title FROM phases WHERE phases.id=tasks.phase_id)='Spoken English'
                       THEN 'English' ELSE 'Cyber Security' END)""",
                (settings["roadmap_deadline"], settings["roadmap_start"]),
            )
            conn.execute(
                """INSERT INTO completion_history(task_id,title,event,recorded_at,due_date)
                   SELECT id,title,'Completed',completed_on,due_date FROM tasks
                   WHERE completed_on<>'' AND NOT EXISTS(SELECT 1 FROM tasks child WHERE child.parent_id=tasks.id)"""
            )
            conn.execute(
                """INSERT INTO completion_history(task_id,title,occurrence_date,event,recorded_at,due_date)
                   SELECT task_id,title,occurrence_date,'Completed',recurring_completions.completed_on,occurrence_date
                   FROM recurring_completions JOIN tasks ON tasks.id=task_id"""
            )
            conn.execute("INSERT INTO schema_migrations VALUES (2,?)", (datetime.now().isoformat(timespec="seconds"),))
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Migration found an invalid relationship. The original database was preserved.")
            conn.execute("PRAGMA user_version=2")
    finally:
        conn.execute("PRAGMA foreign_keys=ON")
