"""Project creation, import preview, and portable file templates."""
import csv
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import TclError, filedialog, messagebox

import customtkinter as ctk

from .project_io import (
    HEADERS, blank_project, import_project, markdown_project, project_document,
    read_project, rebase_template, undo_import, validated,
)
from .task_view import named_choices
from .widgets import MUTED, Form, button, label

EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="toodle-import")
EXAMPLE = ["University assignment", "Research", "Find sources", "Read a course resource", "", "",
           "2027-01-15", "", 30, "Medium", "Not Started", "University", "", ""]
MARKDOWN = """# University assignment

## Research

### Find sources

- [ ] Read a course resource | due: 2027-01-15 | estimate: 30m
"""


def export_project_file(document, destination):
    path = Path(destination)
    extension = path.suffix.lower()
    if extension == ".json":
        path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
        return
    title = document["project"]["title"]
    if extension == ".md":
        lines = ["# " + title]
        for phase in document["phases"] + ([{"title": "Tasks", "tasks": document["tasks"]}] if document["tasks"] else []):
            lines.extend(["", "## " + phase["title"]])
            for main in phase["tasks"]:
                lines += ["", "### " + main["title"]]
                def bullets(items, level=0):
                    for item in items:
                        mark = "x" if item.get("status") == "Completed" else " "
                        meta = [f'{field}: {item[key]}' for key, field in (
                            ("due_date","due"),("estimate_minutes","estimate"),("priority","priority"),
                            ("notes","notes"),("tags","tags"),
                        ) if item.get(key)]
                        lines.append("  " * level + f'- [{mark}] {item["title"]}' + "".join(" | " + part for part in meta))
                        bullets(item.get("children", []), level + 1)
                bullets(main.get("children", []))
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return
    rows = []
    keys = ("description", "start_date", "due_date", "scheduled_date", "estimate_minutes",
            "priority", "status", "category", "tags", "notes")
    for phase in document["phases"] + ([{"title": "Tasks", "tasks": document["tasks"]}] if document["tasks"] else []):
        for main in phase["tasks"]:
            rows.append([title, phase["title"], main["title"], "", *(main.get(key, "") for key in keys)])
            def children(items, prefix=""):
                for item in items:
                    name = prefix + item["title"]
                    rows.append([title, phase["title"], main["title"], name, *(item.get(key, "") for key in keys)])
                    children(item.get("children", []), name + " / ")
            children(main.get("children", []))
    if extension == ".csv":
        with path.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(HEADERS)
            writer.writerows(["'" + item if isinstance(item, str) and item.lstrip().startswith(("=", "+", "-", "@"))
                              else item for item in row] for row in rows)
    elif extension == ".xlsx":
        from openpyxl import Workbook

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Project tasks"
        sheet.append(HEADERS)
        for row in rows:
            sheet.append(row)
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        sheet.freeze_panes = "D2"
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = 24
        workbook.save(path)
    else:
        raise ValueError("Choose Markdown, Excel, CSV, or JSON.")


def sample(destination):
    document = markdown_project(MARKDOWN)
    export_project_file(document, destination)


def save_template(app, project_id):
    document = project_document(app.store, project_id, template=True)
    document["template_anchor"] = app.store.today().isoformat()
    with app.store.conn:
        app.store._insert("project_templates", {"title": document["project"]["title"], "content": json.dumps(document)})
    app.notice("Project template saved.")


def open_wizard(app, on_saved=None):
    choices = ("Create manually", "Import file", "Paste formatted text", "Duplicate existing project", "Use saved template")
    on_saved = on_saved or (lambda _identifier: app.show("Projects"))

    def open_method(kind):
        if kind == "Create manually":
            def manual(values):
                name = values["title"].strip()
                if not name:
                    raise ValueError("Enter a project name.")
                data = markdown_project(values["hierarchy"], name) if values["hierarchy"].strip() else blank_project(name)
                data["project"].update(description=values["description"], start_date=values["start_date"],
                                       due_date=values["due_date"])
                validated(data)
                app.after(5, lambda: preview(app, data, on_saved))

            form = Form(app, "Project information and hierarchy", manual, "Review")
            form.add("title", "Project name")
            form.add("description", "Description", multiline=True)
            form.add("start_date", "Start date", date_picker=True)
            form.add("due_date", "Deadline", date_picker=True)
            form.add("hierarchy", "Optional phases, tasks, and subtasks", "", multiline=True)
            label(app, form.body, "Use ## Phase, ### Main task, and - [ ] Subtask. Add deadlines in the review.",
                  wraplength=470, justify="left", tone=MUTED).pack(anchor="w")
        elif kind == "Paste formatted text":
            def paste(values):
                data = markdown_project(values["source"], values["title"].strip())
                validated(data)
                app.after(5, lambda: preview(app, data, on_saved))

            form = Form(app, "Paste project outline", paste, "Review")
            form.add("title", "Project name override")
            form.add("source", "Markdown or formatted text", multiline=True)
        elif kind == "Import file":
            file_form(app, on_saved)
        else:
            projects = kind == "Duplicate existing project"
            rows = app.store.rows("SELECT id,title FROM " + ("projects" if projects else "project_templates") + " ORDER BY title,id")
            if not rows:
                app.notice("No saved examples are available.")
                open_wizard(app, on_saved)
                return
            options = {f'{row["title"]} · #{row["id"]}': row["id"] for row in rows}

            def choose(values):
                identifier = options[values["source"]]
                data = (project_document(app.store, identifier, template=True) if projects
                        else json.loads(app.store.row("project_templates", identifier)["content"]))
                data["project"]["title"] = values["title"].strip() or data["project"]["title"] + " (copy)"
                if values["date"]:
                    rebase_template(data, values["date"])
                app.after(5, lambda: preview(app, data, on_saved))

            form = Form(app, kind, choose, "Review")
            form.add("source", "Project or template", choices=options)
            form.add("title", "New project name")
            form.add("date", "Rebase dates to (optional)", date_picker=True)

    # Queue the next dialog on the root so closing this modal does not cancel it.
    wizard = Form(app, "Add project", lambda values: app.after(5, lambda: open_method(values["method"])), "Continue")
    wizard.add("method", "Creation method", choices=choices)
    templates = ctk.CTkFrame(wizard.body, fg_color="transparent")
    templates.pack(fill="x", pady=8)
    for kind in ("xlsx", "md", "csv", "json"):
        button(app, templates, kind.upper() + " template", lambda ext=kind: app.save_file(
            "Save project template", "toodle-template." + ext, "." + ext, sample
        ), width=85).pack(side="left", padx=2)
    return wizard


def file_form(app, on_saved):
    def submit(values):
        options = {}
        for line in values["mapping"].splitlines():
            if not line.strip():
                continue
            old, sep, new = line.partition("=")
            if not sep or not old.strip() or not new.strip():
                raise ValueError("Map columns as Existing header = Toodle header, one per line.")
            options[old.strip()] = new.strip()
        path = values["path"].strip().strip('"')
        if not path:
            raise ValueError("Select a project file.")
        paths = tuple(part.strip() for part in values["sheets"].split(",") if part.strip())
        future = EXECUTOR.submit(read_project, path, title=values["title"].strip(),
                                 delimiter=values["delimiter"], mapping=options, sheets=paths)
        app.notice("Reading project file…")
        def poll():
            if not future.done():
                app.after(80, poll)
                return
            try:
                result = future.result()
            except Exception as error:
                app.alert(error)
                retry = file_form(app, on_saved)
                for key, value in values.items():
                    widget = retry.inputs[key]
                    widget.delete("1.0", "end") if isinstance(widget, ctk.CTkTextbox) else widget.delete(0, "end")
                    widget.insert("1.0" if isinstance(widget, ctk.CTkTextbox) else 0, value)
                return
            preview(app, result, on_saved)
        app.after(80, poll)

    form = Form(app, "Import a project file", submit, "Read and preview")
    path_field = form.add("path", "File path")
    def select():
        name = filedialog.askopenfilename(parent=form, filetypes=[("Project files", "*.xlsx *.csv *.md *.json *.txt")])
        if name:
            path_field.delete(0, "end")
            path_field.insert(0, name)
    button(app, form.body, "Browse", select).pack(anchor="w", pady=5)
    try:
        from tkinterdnd2 import DND_FILES
        form.tk.call("tkdnd::drop_target", "register", path_field._entry._w, (DND_FILES,))
        def received(data):
            names = form.tk.splitlist(data)
            if names:
                path_field.delete(0, "end")
                path_field.insert(0, names[0])
        command = form.register(received)
        form.tk.call("bind", path_field._entry._w, "<<Drop>>", command + " %D")
        label(app, form.body, "Drop a file into the path field.", tone=MUTED).pack(anchor="w")
    except (ImportError, RuntimeError, TclError, AttributeError):
        pass
    form.add("title", "Project name override")
    form.add("delimiter", "CSV delimiter", ",")
    form.add("sheets", "Excel worksheets (blank for all)")
    form.add("mapping", "Optional header mapping (Old = New)", multiline=True)
    return form


def preview(app, data, on_saved):
    choices = named_choices(app.store, "projects", "Create a new project")

    def review():
        try:
            _, counts, warnings = validated(json.loads(textbox.get("1.0", "end-1c")))
            summary.configure(text=(
                f'{counts["phases"]} phases · {counts["main"]} main tasks · {counts["subtasks"]} subtasks'
                f' · {counts["completed"]} complete · {counts["duplicates"]} duplicates'
                f' · {counts["minutes"]} min\n' + "\n".join(warnings[:12])
            ))
            return True
        except (ValueError, TypeError, KeyError, RecursionError) as error:
            summary.configure(text=f"Needs correction · {error}")
            return False

    def save(values):
        if not review():
            raise ValueError("Correct the preview before importing.")
        document = json.loads(values["outline"])
        destination = choices[values["merge"]]
        def add_again():
            identifier, count, _warnings = import_project(app.store, document,
                existing=destination, skip_duplicates=values["skip"])
            on_saved(identifier)
            return count
        count = add_again()
        app.remember(lambda: (undo_import(app.store), app.refresh()), add_again,
                     f"Project saved · {count} tasks added")

    form = Form(app, "Review project and validate", save, "Save project")
    form.add("merge", "Destination", choices=choices)
    form.add("skip", "Skip duplicate tasks in the same branch", True, check=True)
    summary = label(app, form.body, "", wraplength=490, justify="left", tone=MUTED)
    summary.pack(anchor="w")
    textbox = form.add("outline", "Editable project hierarchy", json.dumps(data, indent=2, ensure_ascii=False), multiline=True)
    textbox.configure(height=280)
    button(app, form.body, "Validate changes", review, width=110).pack(anchor="w", pady=6)
    review()
    return form


def confirm_undo(app):
    if messagebox.askyesno("Undo latest project import", "Remove the unchanged items from the latest import?",
                           parent=app):
        app.action(lambda: undo_import(app.store), success="Project import undone.")
