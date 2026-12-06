"""Operations on categories, roadmaps, phases and project branches."""
import re

from .store import PHASE_FIELDS, PLANNING_FIELDS, TASK_FIELDS, fields


def group_save(store, table_name, values, identifier=None):
    if table_name == "categories":
        record = fields(values, dict(title="", description="", icon="", color="#64748B", due_date=""))
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", record["color"]):
            raise ValueError("Use a category color in #RRGGBB format.")
    elif table_name == "roadmaps":
        record = fields(values, PHASE_FIELDS)
    else:
        raise ValueError("Choose a valid organization type.")
    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        if identifier is None:
            return store._insert(table_name, record | {"position": store._next_position(table_name)})
        store._update(table_name, identifier, record)
    return identifier


def group_duplicate(store, table_name, identifier):
    if table_name not in ("categories", "roadmaps", "phases", "projects"):
        raise ValueError("Choose a valid organization type.")
    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        original = store.row(table_name, identifier)
        values = {key: value for key, value in original.items() if key != "id"}
        title = original["title"] + " (copy)"
        if table_name == "categories":
            index = 2
            while store.conn.execute("SELECT 1 FROM categories WHERE title=?", (title,)).fetchone():
                title = f'{original["title"]} (copy {index})'
                index += 1
        values.update(title=title, position=store._next_position(table_name))
        if "archived" in values:
            values["archived"] = 0
        if table_name == "projects":
            import json
            values["progress"] = 0
            values["status"] = "Not Started"
            checklist = json.loads(values["checklist"])
            for item in checklist:
                item["done"] = False
            values["checklist"] = json.dumps(checklist, ensure_ascii=False)
        new = store._insert(table_name, values)
        if table_name == "categories":
            return new
        mapping = {}
        if table_name == "roadmaps":
            for phase in store.rows("SELECT * FROM phases WHERE roadmap_id=? ORDER BY position,id", (identifier,)):
                mapping[phase["id"]] = store._insert("phases", {
                    **{key: value for key, value in phase.items() if key != "id"}, "roadmap_id": new
                })
        elif table_name == "phases":
            mapping[identifier] = new
        relationship = {"phases": "phase_id", "roadmaps": "roadmap_id", "projects": "project_id"}[table_name]
        tasks = store.rows(f"SELECT * FROM tasks WHERE {relationship}=? ORDER BY position,id", (identifier,))
        by_parent = {}
        ids = {item["id"] for item in tasks}
        for task in tasks:
            parent = task["parent_id"] if task["parent_id"] in ids else None
            by_parent.setdefault(parent, []).append(task)

        def copy(task, parent=None):
            details = {key: task[key] for key in (*TASK_FIELDS, *PLANNING_FIELDS, "category_id",
                                                  "roadmap_id", "phase_id", "project_id", "position")}
            details.update(parent_id=parent, status="Not Started", completed_on="", actual_on="", actual_minutes=0,
                           created_at=store.stamp(), updated_at=store.stamp())
            details["phase_id"] = mapping.get(task["phase_id"], task["phase_id"])
            if table_name != "phases":
                details[relationship] = new
            new_task = store._insert("tasks", details)
            for child in by_parent.get(task["id"], []):
                copy(child, new_task)

        for root in by_parent.get(None, []):
            copy(root)
        store._validate_all_schedules()
        store._recalculate()
    return new
