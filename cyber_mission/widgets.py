"""Shared CustomTkinter components for forms, tables, and cards."""

import tkinter as tk
from tkinter import ttk

import customtkinter as ctk

BG = ("#EDF2F8", "#0B0F19")
CARD = ("#FFFFFF", "#131B2A")
FIELD = ("#F3F6FA", "#0F1623")
BORDER = ("#D5DFED", "#26364D")
TEXT = ("#18283D", "#E2E8F0")
MUTED = ("#486077", "#94A3B8")
ACCENT = ("#00739D", "#00BFFF")
PRIMARY = ("#006786", "#00BFFF")
ON_PRIMARY = ("#FFFFFF", "#06151E")
SELECTED = ("#D4ECF7", "#143047")
SUCCESS = ("#117333", "#22C55E")
WARNING = ("#945900", "#F59E0B")
ERROR = ("#B82424", "#EF4444")
PRIORITY_COLORS = {"Critical": ERROR, "High": WARNING, "Medium": ACCENT, "Low": MUTED}


def color(pair):
    return pair[1] if ctk.get_appearance_mode() == "Dark" else pair[0]


def card(parent):
    return ctk.CTkFrame(parent, fg_color=CARD, border_color=BORDER, border_width=1, corner_radius=14)


def label(app, parent, text, *, kind="body", tone=TEXT, **kwargs):
    return ctk.CTkLabel(parent, text=text, font=app.fonts[kind], text_color=tone, **kwargs)


def button(app, parent, text, command, *, primary=False, width=80, **kwargs):
    return ctk.CTkButton(
        parent, text=text, command=command, font=app.fonts["small"], width=width,
        fg_color=PRIMARY if primary else FIELD, hover_color=("#087C9E", "#26C8FC") if primary else SELECTED,
        text_color=ON_PRIMARY if primary else TEXT, height=32, corner_radius=8, **kwargs,
    )


def entry(app, parent, value="", width=160, placeholder=""):
    widget = ctk.CTkEntry(
        parent, font=app.fonts["body"], width=width, height=34,
        placeholder_text=placeholder, fg_color=FIELD, border_color=BORDER, text_color=TEXT,
    )
    if value != "":
        widget.insert(0, str(value))
    return widget


def option(app, parent, values, value=None, command=None, width=135):
    widget = ctk.CTkOptionMenu(
        parent, values=list(values), command=command, font=app.fonts["small"],
        dropdown_font=app.fonts["small"], width=width, height=32,
        fg_color=FIELD, button_color=BORDER, button_hover_color=SELECTED,
        text_color=TEXT, dropdown_fg_color=CARD, dropdown_text_color=TEXT,
    )
    widget.set(value if value is not None else values[0])
    return widget


def search_entry(app, parent, callback, placeholder):
    widget = entry(app, parent, placeholder=placeholder)
    pending = None

    def changed(_event):
        nonlocal pending
        if pending is not None:
            widget.after_cancel(pending)
        pending = widget.after(150, run)

    def run():
        nonlocal pending
        pending = None
        callback()

    widget.bind("<KeyRelease>", changed)
    return widget


def scrolling(parent):
    return ctk.CTkScrollableFrame(
        parent, fg_color="transparent", corner_radius=0,
        scrollbar_button_color=BORDER, scrollbar_button_hover_color=MUTED,
    )


def configure_table_style(app):
    style = ttk.Style(app)
    style.theme_use("clam")
    size = int(app.store.settings()["font_size"])
    style.configure(
        "Mission.Treeview", background=color(CARD), fieldbackground=color(CARD),
        foreground=color(TEXT), rowheight=max(30, size + 15), font=("Segoe UI", size - 1),
        borderwidth=0, relief="flat",
    )
    style.map("Mission.Treeview", background=[("selected", color(SELECTED))],
              foreground=[("selected", color(TEXT))])
    style.configure("Mission.Treeview.Heading", background=color(FIELD), foreground=color(MUTED),
                    relief="flat", font=("Segoe UI", size - 2, "bold"), padding=(8, 8))
    style.map("Mission.Treeview.Heading", background=[("active", color(SELECTED))])


def table(parent, columns, *, tree=False, height=13):
    wrapper = card(parent)
    wrapper.rowconfigure(0, weight=1)
    wrapper.columnconfigure(0, weight=1)
    identifiers = [name for name, _, _ in columns if name != "#0"]
    widget = ttk.Treeview(
        wrapper, style="Mission.Treeview", columns=identifiers, selectmode="browse",
        show="tree headings" if tree else "headings", height=height,
    )
    for index, (name, title, width) in enumerate(columns):
        widget.heading(name, text=title, anchor="w")
        widget.column(name, width=width, minwidth=50, stretch=index == 0)
    vertical = ctk.CTkScrollbar(wrapper, command=widget.yview, button_color=BORDER)
    horizontal = ctk.CTkScrollbar(
        wrapper, command=widget.xview, orientation="horizontal", button_color=BORDER,
    )
    widget.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    widget.grid(row=0, column=0, sticky="nsew", padx=(4, 0), pady=(4, 0))
    vertical.grid(row=0, column=1, sticky="ns", padx=(0, 4), pady=(4, 0))
    horizontal.grid(row=1, column=0, sticky="ew", padx=(4, 0), pady=(0, 4))
    return wrapper, widget


class Form(ctk.CTkToplevel):
    def __init__(self, app, title, submit, save_text="Save"):
        super().__init__(app)
        self.app = app
        self.submit = submit
        self.inputs = {}
        self.title(title)
        self.configure(fg_color=BG)
        width, height = min(610, app.winfo_width()), min(710, app.winfo_height())
        self.geometry(f"{width}x{height}+{app.winfo_rootx() + 30}+{app.winfo_rooty() + 20}")
        self.minsize(410, 340)
        self.transient(app)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        label(app, self, title, kind="heading").grid(row=0, column=0, sticky="w", padx=24, pady=(18, 8))
        self.body = scrolling(self)
        self.body.grid(row=1, column=0, sticky="nsew", padx=20)
        self.body.columnconfigure(0, weight=1)
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=2, column=0, sticky="ew", padx=20, pady=(8, 15))
        self.error = label(app, footer, "", tone=ERROR, kind="small", wraplength=540, justify="left")
        self.error.pack(anchor="w", fill="x")
        button(app, footer, save_text, self.save, primary=True).pack(side="right", padx=(8, 0))
        button(app, footer, "Cancel", self.destroy).pack(side="right")
        self.bind("<Escape>", lambda _event: self.destroy())
        self.after(20, self.activate)

    def activate(self):
        self.grab_set()
        first = next(iter(self.inputs.values()), None)
        if isinstance(first, (ctk.CTkEntry, ctk.CTkTextbox)):
            first.focus_set()
        else:
            self.focus_set()

    def add(self, key, caption, value="", *, choices=None, multiline=False, check=False, command=None):
        if check:
            var = tk.BooleanVar(value=bool(value))
            widget = ctk.CTkCheckBox(
                self.body, text=caption, variable=var, font=self.app.fonts["body"],
                text_color=TEXT, fg_color=PRIMARY, hover_color=ACCENT, checkmark_color=ON_PRIMARY,
            )
            widget.pack(anchor="w", pady=(10, 5))
            self.inputs[key] = var
            return widget
        label(self.app, self.body, caption, kind="small", tone=MUTED).pack(anchor="w", pady=(7, 1))
        if choices is not None:
            widget = option(self.app, self.body, choices, value, command)
        elif multiline:
            widget = ctk.CTkTextbox(
                self.body, height=72, font=self.app.fonts["body"], fg_color=FIELD,
                text_color=TEXT, border_color=BORDER, border_width=1, wrap="word",
            )
            widget.insert("1.0", value)
        else:
            widget = entry(self.app, self.body, value)
        widget.pack(fill="x", pady=(0, 3))
        self.inputs[key] = widget
        return widget

    def save(self):
        values = {
            key: widget.get("1.0", "end-1c") if isinstance(widget, ctk.CTkTextbox) else widget.get()
            for key, widget in self.inputs.items()
        }
        try:
            self.submit(values)
        except self.app.user_errors as error:
            self.error.configure(text=str(error))
        else:
            self.destroy()
