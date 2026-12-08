"""Undo field changes without rolling back unrelated user activity."""


def read_branch(store, identifier):
    branch = {row["id"]: {key: value for key, value in row.items() if key not in ("id","level","updated_at")}
              for row in store.subtree(identifier)}
    completions = store._completion_dates()
    return branch, {key: completions[key] for key in branch}


def apply_change(store, before, after):
    old_tasks, old_days = before
    new_tasks, new_days = after
    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        from .roadmap_views import require_dependencies

        require_dependencies(store, [identifier for identifier, old in old_tasks.items()
                                     if old["status"] != "Completed" and new_tasks[identifier]["status"] == "Completed"])
        for identifier, old in old_tasks.items():
            desired = new_tasks[identifier]
            current = store.row("tasks", identifier)
            changed = {key: value for key, value in desired.items() if old[key] != value}
            if any(current[k] != old[k] for k in changed):
                raise ValueError("That task has changed since this action was recorded.")
            if changed:
                store._update("tasks", identifier, changed | {"updated_at": store.stamp()})
            if "status" in changed and not current["recurring"] and not store.conn.execute(
                "SELECT 1 FROM tasks WHERE parent_id=?", (identifier,)
            ).fetchone():
                if "Completed" in (old["status"], desired["status"]):
                    store._record_history(current, "Completed" if desired["status"] == "Completed" else "Reopened")
            for day in old_days[identifier].keys() | new_days[identifier].keys():
                previous, wanted = old_days[identifier].get(day), new_days[identifier].get(day)
                if previous == wanted:
                    continue
                actual = store.conn.execute("SELECT completed_on FROM recurring_completions WHERE task_id=? AND occurrence_date=?",
                                            (identifier, day)).fetchone()
                if (actual[0] if actual else None) != previous:
                    raise ValueError("That occurrence has changed since this action was recorded.")
                if wanted:
                    store.conn.execute("INSERT OR REPLACE INTO recurring_completions VALUES(?,?,?)", (identifier, day, wanted))
                else:
                    store.conn.execute("DELETE FROM recurring_completions WHERE task_id=? AND occurrence_date=?", (identifier, day))
                store._record_history(current, "Completed" if wanted else "Reopened", day)
        store._validate_all_schedules()
        store._recalculate()
