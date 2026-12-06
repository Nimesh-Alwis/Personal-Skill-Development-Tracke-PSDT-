"""Shared CustomTkinter components for forms, tables, and cards."""

import tkinter as tk
from tkinter import ttk

import customtkinter as ctk

from .branding import set_window_icon

SIDEBAR = ["#EEEAE1", "#141414"]
BG = ["#F3F0E8", "#101010"]
CARD = ["#FFFFFF", "#1B1B1B"]
FIELD = ["#F3F0E8", "#222222"]
BORDER = ["#E0DDD5", "#303030"]
TEXT = ["#171717", "#F5F2E9"]
MUTED = ["#666666", "#A0A0A0"]
ACCENT = ["#AA3D0B", "#FF7139"]
PRIMARY = ["#F97316", "#FF7139"]
ON_PRIMARY = ["#171717", "#171717"]
SELECTED = ["#F0DED0", "#37251D"]
SUCCESS = ("#117333", "#22C55E")
WARNING = ("#945900", "#EAB308")
ERROR = ("#B82424", "#EF4444")
PALETTE = {key: value for key, value in (
    ("background", BG), ("sidebar", SIDEBAR), ("card", CARD), ("field", FIELD),
    ("border", BORDER), ("text", TEXT), ("muted", MUTED), ("accent", PRIMARY),
)}
DEFAULT_PALETTE = {key: value.copy() for key, value in PALETTE.items()}


def apply_palette(encoded):
    import json
    import re

    custom = json.loads(encoded or "{}")
    if not isinstance(custom, dict):
        raise ValueError("Theme colors must be grouped by Dark or Light.")
    for mode, values in custom.items():
        if mode not in ("Light", "Dark") or not isinstance(values, dict):
            raise ValueError("Choose a supported theme mode.")
        if any(key not in PALETTE or not re.fullmatch(r"#[0-9a-fA-F]{6}", value)
               for key, value in values.items()):
            raise ValueError("Enter theme colors as #RRGGBB.")
    for key, value in PALETTE.items():
        value[:] = [custom.get(mode, {}).get(key, DEFAULT_PALETTE[key][index])
                    for index, mode in enumerate(("Light", "Dark"))]
    ACCENT[:] = [custom.get("Light", {}).get("accent", "#AA3D0B"), PRIMARY[1]]


PRIORITY_COLORS = {"Critical": ERROR, "High": WARNING, "Medium": ACCENT, "Low": MUTED}


def color(pair):
    return pair[1] if ctk.get_appearance_mode() == "Dark" else pair[0]


def readable_color(value):
    background = color(CARD)
    foreground = tuple(int(value[index:index + 2], 16) / 255 for index in (1, 3, 5))
    backdrop = tuple(int(background[index:index + 2], 16) / 255 for index in (1, 3, 5))

    def luminance(rgb):
        return sum(weight * (part / 12.92 if part < 0.04045 else ((part + 0.055) / 1.055) ** 2.4)
                   for weight, part in zip((0.2126, 0.7152, 0.0722), rgb))

    base = luminance(backdrop)
    target = 1 if base < 0.3 else 0
    for step in range(11):
        mixed = tuple(channel + (target - channel) * step / 10 for channel in foreground)
        ink = luminance(mixed)
        if (max(ink, base) + 0.05) / (min(ink, base) + 0.05) >= 4.5:
            return "#" + "".join(f"{round(part * 255):02X}" for part in mixed)
    return color(TEXT)


def card(parent):
    return ctk.CTkFrame(parent, fg_color=CARD, border_color=BORDER, border_width=1, corner_radius=14)


def label(app, parent, text, *, kind="body", tone=TEXT, **kwargs):
    return ctk.CTkLabel(parent, text=text, font=app.fonts[kind], text_color=tone, **kwargs)


def button(app, parent, text, command, *, primary=False, width=80, **kwargs):
    return ctk.CTkButton(
        parent, text=text, command=command, font=app.fonts["small"], width=width,
        fg_color=PRIMARY if primary else FIELD, hover_color=("#FFA364", "#FF955F") if primary else SELECTED,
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
    choices = list(values)
    widget = ctk.CTkOptionMenu(
        parent, values=choices, command=command, font=app.fonts["small"],
        dropdown_font=app.fonts["small"], width=width, height=32,
        fg_color=FIELD, button_color=BORDER, button_hover_color=SELECTED,
        text_color=TEXT, dropdown_fg_color=CARD, dropdown_text_color=TEXT,
    )
    widget.set(value if value in choices else choices[0])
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
    spacing = 10 if app.store.settings().get("density") == "Compact" else 15
    style.configure(
        "Mission.Treeview", background=color(CARD), fieldbackground=color(CARD),
        foreground=color(TEXT), rowheight=max(25, size + spacing), font=("Segoe UI", size - 1),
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
        set_window_icon(self)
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
        self.activate_job = self.after(20, self.activate)

    def activate(self):
        self.activate_job = None
        self.grab_set()
        first = next(iter(self.inputs.values()), None)
        if isinstance(first, (ctk.CTkEntry, ctk.CTkTextbox)):
            first.focus_set()
        else:
            self.focus_set()

    def destroy(self):
        if self.activate_job is not None:
            self.after_cancel(self.activate_job)
            self.activate_job = None
        super().destroy()

    def add(self, key, caption, value="", *, choices=None, multiline=False, check=False, command=None, date_picker=False):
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
        if date_picker:
            from .dates_ui import DateField

            widget = DateField(self.app, self.body, value)
        elif choices is not None:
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
