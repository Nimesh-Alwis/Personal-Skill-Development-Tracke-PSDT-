"""Keyboard-accessible command and workspace search."""
from .agenda import load_tasks
from .project_wizard import open_wizard
from .task_view import show_task_form
from .visibility import hidden_ids
from .widgets import Form, button, table


def search_results(store, query, include_muted):
    word = query.strip().casefold()
    if not word:
        return []
    hidden = set() if include_muted else hidden_ids(store)
    projects = store.rows("SELECT * FROM projects ORDER BY title,id")
    muted = {row["id"] for row in projects if row["is_muted"] or row["archived"]}
    def matches(record, fields):
        return word in " ".join(str(record.get(key) or "") for key in fields).casefold()
    results = []
    for row in load_tasks(store):
        if row["id"] not in hidden and not row["archived"] and matches(
            row, ("title","description","category","tags","notes","phase","project","roadmap")
        ):
            results.append(("Task", row["title"], row["id"]))
    for row in projects:
        if (include_muted or row["id"] not in muted) and matches(row, ("title","description","tags","notes")):
            results.append(("Project", row["title"], row["id"]))
    for group, table_name, keys in (("Journal","journal",("title","notes","understood","exercises","commands")),
                                     ("Phase","phases",("title","description","notes")),
                                     ("Category","categories",("title","description"))):
        for row in store.rows(f"SELECT * FROM {table_name} ORDER BY id"):
            related_project = row.get("project_id")
            if group == "Phase" and not related_project and row.get("roadmap_id"):
                related_project = store.row("roadmaps",row["roadmap_id"])["project_id"]
            if (include_muted or related_project not in muted and row.get("task_id") not in hidden) and matches(row,keys):
                results.append((group,row["title"],row["id"]))
    return results[:250]


def open_palette(app, initial="", search_only=False):
    commands = {
        "Quick add task": lambda: show_task_form(app, quick=True),
        "Add or import project": lambda: open_wizard(app),
        "Start focus session": lambda: app.show("Focus Mode"),
        "Change theme": app.switch_theme,
        "Manage or mute projects": lambda: app.show("Projects"),
        "Find muted projects": lambda: (app.show("Projects"), app.view.scope.set("Muted"), app.view.refresh()),
        "Search tasks": lambda: app.show("All Tasks"),
    } | {f"Open {page}": lambda page=page: app.show(page) for page in (
        "Dashboard","Calendar","Today","All Tasks","Time Tracker","Learning Journal","Settings"
    )}
    rows = []

    def open_current(_values=None):
        selection = tree.selection()
        if not rows:
            raise ValueError("Choose a command or search result.")
        group,title,value = rows[int(selection[0])] if selection else rows[0]
        def run():
            if group == "Command":
                commands[title]()
            elif group == "Task":
                show_task_form(app, app.store.row("tasks", value))
            elif group == "Project":
                app.show("Projects")
                app.view.scope.set("All")
                app.view.refresh(value)
                app.view.edit()
            elif group == "Journal":
                app.show("Learning Journal")
                app.view.refresh(value)
                app.view.edit()
            elif group == "Category":
                from .organization import categories_dialog

                categories_dialog(app)
            else:
                from .task_view import show_phase_form

                show_phase_form(app, app.store.row("phases",value))
        app.after(5, run)

    form = Form(app, "Search workspace" if search_only else "Command palette", open_current, "Open")
    query = form.add("query", "Search", initial)
    check = form.add("include", "Include muted results", check=True)
    wrapper, tree = table(form.body, (("type","Type",85),("result","Result",330)), height=10)
    wrapper.pack(fill="both", expand=True, pady=5)

    def refresh(_event=None):
        text = query.get().strip()
        rows[:] = search_results(app.store,text,form.inputs["include"].get())
        if not search_only:
            rows[:0] = [("Command",key,None) for key in commands if text.casefold() in key.casefold()]
        tree.delete(*tree.get_children())
        for index, (group,title,_value) in enumerate(rows):
            tree.insert("", "end", iid=str(index), values=(group,title))
        if rows:
            tree.selection_set("0")

    query.bind("<KeyRelease>", refresh)
    check.configure(command=refresh)
    query.bind("<Return>", lambda _event: form.save())
    tree.bind("<Return>", lambda _event: form.save())
    tree.bind("<Double-1>", lambda _event: form.save())
    button(app, form.body, "Refresh results", refresh).pack(anchor="w", pady=3)
    refresh()
