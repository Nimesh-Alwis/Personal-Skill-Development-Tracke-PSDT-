"""Persist visual roadmap state without rewriting existing task records."""
from datetime import datetime
from pathlib import Path

from .migrations import snapshot

TABLES = ("roadmap_canvases", "task_dependencies", "roadmap_templates")
DDL = (
    "ALTER TABLE tasks ADD COLUMN roadmap_blocked INTEGER NOT NULL DEFAULT 0 CHECK(roadmap_blocked IN (0,1))",
    """CREATE TABLE roadmap_canvases (
        roadmap_id INTEGER PRIMARY KEY REFERENCES roadmaps(id) ON DELETE CASCADE,
        state TEXT NOT NULL DEFAULT '{}', revision INTEGER NOT NULL DEFAULT 0,
        archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)))""",
    """CREATE TABLE task_dependencies (
        source_id INTEGER REFERENCES tasks(id) ON DELETE CASCADE,
        target_id INTEGER REFERENCES tasks(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK(kind IN ('FS','SS','FF','SF')),
        enforce INTEGER NOT NULL DEFAULT 0 CHECK(enforce IN (0,1)),
        PRIMARY KEY(source_id,target_id), CHECK(source_id<>target_id),
        CHECK(source_id IS NOT NULL AND target_id IS NOT NULL)) WITHOUT ROWID""",
    "CREATE INDEX task_dependencies_target ON task_dependencies(target_id)",
    "CREATE TABLE roadmap_templates (id INTEGER PRIMARY KEY, title TEXT NOT NULL, document TEXT NOT NULL)",
)


def migrate_v3(conn, path=None):
    if conn.execute("PRAGMA user_version").fetchone()[0] >= 4:
        return
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    if path is not None:
        snapshot(conn, Path(path).parent / "backups" / f"before-roadmaps-v4-{stamp}.sqlite3")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] >= 4:
            return
        for statement in DDL:
            conn.execute(statement)
        conn.execute("INSERT INTO schema_migrations VALUES (4,?)", (datetime.now().isoformat(),))
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Roadmap migration found an invalid relationship. The database was preserved.")
        conn.execute("PRAGMA user_version=4")
