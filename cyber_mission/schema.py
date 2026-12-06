VERSION = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS phases (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    start_date TEXT NOT NULL DEFAULT '', due_date TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phase_id INTEGER NOT NULL REFERENCES phases(id) ON DELETE CASCADE,
    parent_id INTEGER REFERENCES tasks(id) ON DELETE CASCADE,
    title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Not Started'
        CHECK (status IN ('Not Started','In Progress','Completed','On Hold')),
    priority TEXT NOT NULL DEFAULT 'Medium'
        CHECK (priority IN ('Critical','High','Medium','Low')),
    start_date TEXT NOT NULL DEFAULT '', due_date TEXT NOT NULL DEFAULT '',
    estimate_minutes INTEGER NOT NULL DEFAULT 0 CHECK (estimate_minutes >= 0),
    actual_minutes INTEGER NOT NULL DEFAULT 0 CHECK (actual_minutes >= 0),
    actual_on TEXT NOT NULL DEFAULT '',
    completed_on TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '', resources TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL,
    recurring INTEGER NOT NULL DEFAULT 0 CHECK (recurring IN (0,1))
);
CREATE INDEX IF NOT EXISTS tasks_tree ON tasks(phase_id, parent_id, position);
CREATE TABLE IF NOT EXISTS recurring_completions (
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    occurrence_date TEXT NOT NULL, completed_on TEXT NOT NULL,
    PRIMARY KEY (task_id, occurrence_date)
);
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    technologies TEXT NOT NULL DEFAULT '', github TEXT NOT NULL DEFAULT '',
    start_date TEXT NOT NULL DEFAULT '', due_date TEXT NOT NULL DEFAULT '',
    progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
    checklist TEXT NOT NULL DEFAULT '[]', notes TEXT NOT NULL DEFAULT '',
    files TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'Not Started'
        CHECK (status IN ('Not Started','In Progress','Completed','On Hold'))
);
CREATE TABLE IF NOT EXISTS journal (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, title TEXT NOT NULL,
    understood TEXT NOT NULL DEFAULT '', exercises TEXT NOT NULL DEFAULT '',
    problems TEXT NOT NULL DEFAULT '', solutions TEXT NOT NULL DEFAULT '',
    commands TEXT NOT NULL DEFAULT '', resources TEXT NOT NULL DEFAULT '',
    minutes INTEGER NOT NULL DEFAULT 0 CHECK (minutes >= 0),
    tomorrow TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS study_sessions (
    id INTEGER PRIMARY KEY,
    task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    day TEXT NOT NULL, seconds INTEGER NOT NULL CHECK (seconds > 0),
    category TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS study_day ON study_sessions(day);
"""
