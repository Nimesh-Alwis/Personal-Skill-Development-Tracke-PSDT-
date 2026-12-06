"""Roadmap and category organization controls."""
from tkinter import messagebox

import customtkinter as ctk

from .agenda import deadlines
from .groups import group_duplicate, group_save
from .task_view import TaskView, show_phase_form
from .widgets import ACCENT, MUTED, Form, button, label, option, table


class RoadmapView(TaskView):
    def __init__(self, app, parent):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        bar = app.line(parent, 0)
        self.roadmap_choices = {}
        self.roadmap_menu = option(app, bar, ("All roadmaps",), width=175, command=self.choose)
        self.roadmap_menu.pack(side="left", padx=(0, 5))
        for text, command, width in (
            ("New roadmap", lambda: self.edit_roadmap(True), 91), ("Edit", self.edit_roadmap, 42),
            ("Copy", self.copy_roadmap, 46), ("Delete", self.remove_roadmap, 50),
            ("↑", lambda: self.order_roadmap(-1), 30), ("↓", lambda: self.order_roadmap(1), 30),
            ("Linked tasks", self.linked_tasks, 76),
        ):
            button(app, bar, text, command, width=width).pack(side="left", padx=(0, 4))
        self.roadmap_status = label(app, bar, "", kind="small", tone=MUTED)
        self.roadmap_status.pack(side="left", padx=2)
        inner = ctk.CTkFrame(parent, fg_color="transparent")
        inner.grid(row=1, column=0, sticky="nsew")
        super().__init__(app, inner, "roadmap")
        self.reload_roadmaps()

    def reload_roadmaps(self, selection=None):
        self.roadmap_choices = {"All roadmaps": None, **{
            f'{row["title"]} · #{row["id"]}': row["id"] for row in
            self.store.rows("SELECT * FROM roadmaps ORDER BY position,id")
        }}
        self.roadmap_menu.configure(values=list(self.roadmap_choices))
        selection = self.roadmap_id if selection is None else selection
        self.roadmap_menu.set(next((label for label, key in self.roadmap_choices.items() if key == selection),
                                   "All roadmaps"))
        self.choose(self.roadmap_menu.get())

    def choose(self, choice):
        self.roadmap_id = self.roadmap_choices.get(choice)
        if self.roadmap_id:
            roadmap = self.store.row("roadmaps", self.roadmap_id)
            urgency = deadlines(self.store)(roadmap | {"due_time": "", "status": "Not Started"})
            self.roadmap_status.configure(text=urgency.text, text_color=urgency.color)
        else:
            self.roadmap_status.configure(text="")
        self.refresh()

    def edit_roadmap(self, new=False):
        identifier = None if new else self.roadmap_id
        if not new and identifier is None:
            self.app.notice("Select a roadmap first.")
            return
        record = self.store.row("roadmaps", identifier) if identifier else {}

        def submit(values):
            self.reload_roadmaps(group_save(self.store, "roadmaps", values, identifier))
            self.app.update_nav()

        form = Form(self.app, "Edit roadmap" if record else "New roadmap", submit)
        form.add("title", "Roadmap name", record.get("title", ""))
        form.add("description", "Description", record.get("description", ""), multiline=True)
        form.add("start_date", "Start date", record.get("start_date", ""), date_picker=True)
        form.add("due_date", "Deadline", record.get("due_date", ""), date_picker=True)

    def copy_roadmap(self):
        if self.roadmap_id:
            self.app.action(lambda: self.reload_roadmaps(group_duplicate(self.store, "roadmaps", self.roadmap_id)),
                            refresh=False)

    def remove_roadmap(self):
        if self.roadmap_id and messagebox.askyesno(
            "Delete roadmap", "Delete this roadmap and all its linked tasks?", parent=self.app
        ):
            def remove():
                self.store.delete("roadmaps", self.roadmap_id)
                self.roadmap_id = None
                self.reload_roadmaps()
                self.app.update_nav()

            self.app.action(lambda: self.app.destructive(remove), refresh=False)

    def order_roadmap(self, offset):
        if self.roadmap_id:
            def move():
                self.store.reorder("roadmaps", self.roadmap_id, offset)
                self.reload_roadmaps()
            self.app.action(move, refresh=False)

    def duplicate(self):
        if self.current()[0] == "p":
            self.app.action(lambda: group_duplicate(self.store, "phases", self.current()[1]))
        else:
            super().duplicate()

    def linked_tasks(self):
        self.app.show("All Tasks")
        if self.roadmap_id:
            self.app.view.groups["roadmap"] = self.roadmap_id
            self.app.view.style.set("Tree")
            self.app.view.refresh()


def categories_dialog(app):
    store = app.store
    form = Form(app, "Categories", lambda _values: None, "Close")
    wrapper, tree = table(form.body, (("title", "Category", 210), ("state", "Status", 90), ("color", "Color", 80),
                                      ("due", "Deadline", 95)), height=10)
    wrapper.pack(fill="both", expand=True)
    toolbar = ctk.CTkFrame(form.body, fg_color="transparent")
    toolbar.pack(fill="x", pady=(6, 0))

    def populate(identifier=None):
        tree.delete(*tree.get_children())
        for row in store.rows("SELECT * FROM categories ORDER BY position,id"):
            tree.insert("", "end", iid=str(row["id"]), values=(
                f'{row["icon"]} {row["title"]}', "Archived" if row["archived"] else "Active",
                row["color"], row["due_date"],
            ))
        if identifier and tree.exists(str(identifier)):
            tree.selection_set(str(identifier))

    def chosen():
        selection = tree.selection()
        return store.row("categories", int(selection[0])) if selection else None

    def edit(new=False):
        row = {} if new else chosen()
        if row is None:
            return

        def submit(values):
            identifier = group_save(store, "categories", values, row.get("id"))
            populate(identifier)
            form.after(30, form.activate)

        child = Form(app, "New category" if new else "Edit category", submit)
        child.transient(form)
        child.bind("<Destroy>", lambda event: form.after(30, form.activate) if event.widget == child and form.winfo_exists() else None)
        child.add("title", "Name", row.get("title", ""))
        child.add("icon", "Icon (symbol or short text)", row.get("icon", ""))
        child.add("color", "Color (#RRGGBB)", row.get("color", "#64748B"))
        child.add("description", "Description", row.get("description", ""), multiline=True)
        child.add("due_date", "Deadline", row.get("due_date", ""), date_picker=True)

    def mutate(action):
        row = chosen()
        if not row:
            return
        identifier = row["id"]
        if action == "Copy":
            identifier = group_duplicate(store, "categories", identifier)
        elif action == "Delete":
            if messagebox.askyesno("Delete category", "Remove this category from its assigned tasks?", parent=form):
                app.destructive(lambda: store.delete("categories", identifier))
        elif action == "Archive / restore":
            with store.conn:
                store._update("categories", identifier, {"archived": 1 - row["archived"]})
        else:
            store.reorder("categories", identifier, -1 if action == "↑" else 1)
        populate(identifier)

    button(app, toolbar, "New", lambda: edit(True), width=45).pack(side="left", padx=2)
    button(app, toolbar, "Edit", edit, width=43).pack(side="left", padx=2)
    for action in ("Copy", "Archive / restore", "Delete", "↑", "↓"):
        button(app, toolbar, action, lambda cmd=action: app.action(lambda: mutate(cmd), refresh=False),
               width=35).pack(side="left", padx=2)
    populate()
