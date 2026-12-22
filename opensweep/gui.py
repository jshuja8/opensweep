"""OpenSweep desktop interface.

Pure Tkinter (standard library), so it runs wherever Python runs and bundles
into a single small .exe with PyInstaller. Every colour comes from THEMES, so
light and dark mode share one code path: switching theme rebuilds the window
from the current state.

Threading model: scanning and cleaning run on a worker thread that only puts
messages on a queue; the UI thread polls the queue and is the only thread that
touches widgets.
"""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import font as tkfont
from tkinter import messagebox, ttk

from . import __version__
from .appdata import (append_history, clear_history, data_dir, load_history,
                      load_settings, save_settings)
from .cleaner import clean
from .rules import current_platform, path_vars
from .scanner import running_processes, scan_rule
from .util import human_size

ASSETS = Path(__file__).resolve().parent / "assets"
PROJECT_URL = "https://github.com/jshuja8/opensweep"   # change if your repo differs
PLATFORM_NAMES = {"windows": "Windows", "macos": "macOS", "linux": "Linux"}

THEMES = {
    "light": dict(bg="#F3F5F9", surface="#FFFFFF", surface2="#F5F7FB", border="#E2E7EF",
                  text="#0F172A", muted="#64748B", track="#E7ECF3",
                  sidebar="#0F172A", sidebar_text="#B6C2D6", sidebar_active="#1C2840",
                  accent="#047857", accent_hover="#065F46", accent_text="#FFFFFF",
                  accent_soft="#D1FAE5", warn="#B45309", danger="#B91C1C", tip="#0F172A"),
    "dark": dict(bg="#0B1120", surface="#131B2C", surface2="#1A2338", border="#26314A",
                 text="#E6ECF5", muted="#93A1B8", track="#232E45",
                 sidebar="#070C18", sidebar_text="#A3B1C8", sidebar_active="#151F33",
                 accent="#34D399", accent_hover="#6EE7B7", accent_text="#052E22",
                 accent_soft="#123B30", warn="#FBBF24", danger="#F87171", tip="#1E293B"),
}
CATEGORY_COLORS = {"System": "#6366F1", "Browsers": "#0EA5E9", "Developer": "#F59E0B"}
OTHER_CATEGORY = "#A855F7"


# --------------------------------------------------------------------------- helpers
def round_rect(c: tk.Canvas, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


def open_path(path) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError as e:
        messagebox.showerror("OpenSweep", f"Could not open {path}\n\n{e}")


# --------------------------------------------------------------------------- widgets
class FlatButton(tk.Label):
    """A flat, themed button (a Label, so it looks identical on every OS)."""

    def __init__(self, master, app, text, command=None, kind="primary"):
        self.app, self.kind, self.command = app, kind, command
        self.enabled, self.hover = True, False
        super().__init__(master, text=text, font=app.f["button"], cursor="hand2",
                         padx=app.px(20), pady=app.px(8), bd=0, highlightthickness=1)
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<ButtonRelease-1>", self._click)
        self._paint()

    def _hover(self, on):
        self.hover = on
        self._paint()

    def _paint(self):
        t = self.app.t
        if not self.enabled:
            bg, fg, edge = t["track"], t["muted"], t["track"]
        elif self.kind == "primary":
            bg = t["accent_hover"] if self.hover else t["accent"]
            fg, edge = t["accent_text"], bg
        else:  # secondary
            bg = t["surface2"] if self.hover else t["surface"]
            fg, edge = t["text"], t["border"]
        self.config(bg=bg, fg=fg, highlightbackground=edge, highlightcolor=edge)

    def set_enabled(self, on: bool):
        self.enabled = on
        self.config(cursor="hand2" if on else "arrow")
        self._paint()

    def _click(self, e):
        inside = 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
        if self.enabled and inside and self.command:
            self.command()


class CheckBox(tk.Frame):
    def __init__(self, master, app, text, variable, command=None, tag=None):
        t = app.t
        super().__init__(master, bg=t["surface"], cursor="hand2")
        self.app, self.var, self.command = app, variable, command
        self.size = app.px(18)
        self.box = tk.Canvas(self, width=self.size, height=self.size, bg=t["surface"],
                             highlightthickness=0, bd=0)
        self.box.pack(side="left")
        self.label = tk.Label(self, text=text, bg=t["surface"], fg=t["text"], font=app.f["body"])
        self.label.pack(side="left", padx=(app.px(10), 0))
        clickable = [self, self.box, self.label]
        if tag:
            pill = tk.Label(self, text=tag, bg=t["surface2"], fg=t["muted"], font=app.f["tiny"],
                            padx=app.px(6), pady=0, highlightthickness=1,
                            highlightbackground=t["border"])
            pill.pack(side="left", padx=(app.px(8), 0))
            clickable.append(pill)
        for w in clickable:
            w.bind("<Button-1>", self.toggle)
        self.draw()

    def draw(self):
        t, c, s = self.app.t, self.box, self.size
        c.delete("all")
        if self.var.get():
            round_rect(c, 1, 1, s - 1, s - 1, s * 0.28, fill=t["accent"], outline=t["accent"])
            c.create_line(s * 0.27, s * 0.52, s * 0.44, s * 0.69, s * 0.74, s * 0.34,
                          fill=t["accent_text"], width=max(2, s // 9), capstyle="round",
                          joinstyle="round")
        else:
            round_rect(c, 1, 1, s - 1, s - 1, s * 0.28, fill=t["surface"], outline=t["muted"])

    def toggle(self, _=None):
        if self.app.busy:
            return
        self.var.set(not self.var.get())
        self.draw()
        if self.command:
            self.command()


class Switch(tk.Canvas):
    def __init__(self, master, app, value, command, bg):
        self.app, self.value, self.command = app, value, command
        self.w, self.h = app.px(44), app.px(24)
        super().__init__(master, width=self.w, height=self.h, bg=bg, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.bind("<Button-1>", self.toggle)
        self.draw()

    def draw(self):
        t = self.app.t
        self.delete("all")
        track = t["accent"] if self.value else t["track"]
        round_rect(self, 1, 1, self.w - 1, self.h - 1, self.h / 2, fill=track, outline=track)
        r = self.h / 2 - 3
        x = self.w - self.h / 2 if self.value else self.h / 2
        self.create_oval(x - r, self.h / 2 - r, x + r, self.h / 2 + r, fill="#FFFFFF", outline="")

    def toggle(self, _=None):
        self.value = not self.value
        self.draw()
        self.command(self.value)


class ScrollFrame(tk.Frame):
    """A vertically scrolling container; the scrollbar appears only when needed."""

    def __init__(self, master, app, bg):
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview,
                                 style="Sweep.Vertical.TScrollbar")
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner.bind("<Configure>", self._sync)
        self.canvas.bind("<Configure>", self._sync)

    def _needed(self):
        return self.inner.winfo_reqheight() > self.canvas.winfo_height() + 1

    def _sync(self, _=None):
        """Keep the inner frame as wide as the view and at least as tall."""
        w = self.canvas.winfo_width()
        h = max(self.canvas.winfo_height(), self.inner.winfo_reqheight())
        self.canvas.itemconfigure(self._win, width=w, height=h)
        self.canvas.configure(scrollregion=(0, 0, w, h))
        if self._needed():
            if not self.vsb.winfo_ismapped():
                self.vsb.pack(side="right", fill="y", before=self.canvas)
        elif self.vsb.winfo_ismapped():
            self.vsb.pack_forget()
            self.canvas.yview_moveto(0)

    def scroll(self, step):
        if self._needed():
            self.canvas.yview_scroll(step, "units")

    def clear(self):
        for w in self.inner.winfo_children():
            w.destroy()
        self.canvas.yview_moveto(0)


class Tooltip:
    def __init__(self, widget, text, app):
        self.widget, self.text, self.app = widget, text, app
        self.tip = self.after_id = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<Button-1>", self._hide, add="+")

    def _schedule(self, _):
        self.after_id = self.widget.after(450, self._show)

    def _show(self):
        if self.tip or not self.widget.winfo_exists():
            return
        x = self.widget.winfo_rootx() + self.app.px(8)
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + self.app.px(6)
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        tk.Label(self.tip, text=self.text, bg=self.app.t["tip"], fg="#F1F5F9",
                 font=self.app.f["small"], wraplength=self.app.px(300), justify="left",
                 padx=self.app.px(10), pady=self.app.px(7)).pack()

    def _hide(self, _=None):
        if self.after_id:
            self.widget.after_cancel(self.after_id)
            self.after_id = None
        if self.tip:
            self.tip.destroy()
            self.tip = None


# --------------------------------------------------------------------------- app
class App:
    NAV = (("cleaner", "Cleaner"), ("history", "History"), ("settings", "Settings"),
           ("about", "About"))

    def __init__(self, root: tk.Tk, rules):
        self.root = root
        self.rules = list(rules)
        self.rule_by_id = {r.id: r for r in self.rules}
        self.settings = load_settings()
        self.vars = {r.id: tk.BooleanVar(master=root, value=r.default_enabled) for r in self.rules}
        self.results: list = []   # ScanResults from the last analysis
        self.cleaned: list = []   # CleanResults from the last clean
        self.busy = False
        self.page = "cleaner"
        self.q: queue.Queue = queue.Queue()
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)
        self.images: dict = {}
        self._load_fonts()
        self._load_images()
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            root.bind_all(seq, self._on_wheel, add="+")
        self.build()
        root.after(60, self._poll)

    # ----- basics
    @property
    def t(self) -> dict:
        return THEMES[self.settings["theme"]]

    def px(self, n) -> int:
        return int(round(n * self.scale))

    def _load_fonts(self):
        families = set(tkfont.families(self.root))
        fam = next((f for f in ("Segoe UI Variable Text", "Segoe UI", "SF Pro Text",
                                "Helvetica Neue", "Inter", "Ubuntu", "Cantarell", "DejaVu Sans")
                    if f in families), "TkDefaultFont")
        self.f = {"h1": (fam, 19, "bold"), "h2": (fam, 12, "bold"), "body": (fam, 10),
                  "body_bold": (fam, 10, "bold"), "small": (fam, 9), "small_bold": (fam, 9, "bold"),
                  "tiny": (fam, 8), "tiny_bold": (fam, 8, "bold"), "stat": (fam, 21, "bold"),
                  "button": (fam, 10, "bold"), "brand": (fam, 14, "bold"), "nav": (fam, 10)}

    def _load_images(self):
        for name in ("icon-256", "icon-32"):
            try:
                self.images[name] = tk.PhotoImage(master=self.root, file=str(ASSETS / f"{name}.png"))
            except tk.TclError:
                pass
        if "icon-256" in self.images:
            self.images["icon-64"] = self.images["icon-256"].subsample(4)
            self.root.iconphoto(True, self.images["icon-256"])

    def visible_rules(self):
        return [r for r in self.rules if r.default_enabled or self.settings["show_optional"]]

    def selected_rules(self):
        return [r for r in self.visible_rules() if self.vars[r.id].get()]

    def _style_ttk(self):
        t, s = self.t, ttk.Style(self.root)
        s.theme_use("clam")
        s.configure("Treeview", background=t["surface"], fieldbackground=t["surface"],
                    foreground=t["text"], rowheight=self.px(30), borderwidth=0, font=self.f["body"])
        s.map("Treeview", background=[("selected", t["accent_soft"])],
              foreground=[("selected", t["text"])])
        s.configure("Treeview.Heading", background=t["surface2"], foreground=t["muted"],
                    relief="flat", borderwidth=0, font=self.f["small_bold"],
                    padding=(self.px(8), self.px(7)))
        s.map("Treeview.Heading", background=[("active", t["border"])])
        s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        s.configure("Sweep.Horizontal.TProgressbar", troughcolor=t["track"], background=t["accent"],
                    bordercolor=t["track"], lightcolor=t["accent"], darkcolor=t["accent"],
                    thickness=self.px(6))
        s.configure("Sweep.Vertical.TScrollbar", troughcolor=t["surface"], background=t["border"],
                    bordercolor=t["surface"], arrowcolor=t["muted"], lightcolor=t["border"],
                    darkcolor=t["border"], gripcount=0, arrowsize=self.px(12))
        s.map("Sweep.Vertical.TScrollbar", background=[("active", t["muted"])])

    # ----- frame
    def build(self):
        t = self.t
        for w in self.root.winfo_children():
            w.destroy()
        self.root.configure(bg=t["bg"])
        self._style_ttk()
        self.sidebar = tk.Frame(self.root, bg=t["sidebar"], width=self.px(214))
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.main = tk.Frame(self.root, bg=t["bg"])
        self.main.pack(side="left", fill="both", expand=True)
        self._build_sidebar()
        self.show(self.page)

    def _build_sidebar(self):
        t, sb = self.t, self.sidebar
        brand = tk.Frame(sb, bg=t["sidebar"])
        brand.pack(fill="x", padx=self.px(20), pady=(self.px(24), self.px(28)))
        if "icon-32" in self.images:
            tk.Label(brand, image=self.images["icon-32"], bg=t["sidebar"]).pack(side="left")
        tk.Label(brand, text="OpenSweep", font=self.f["brand"], fg="#FFFFFF",
                 bg=t["sidebar"]).pack(side="left", padx=(self.px(10), 0))

        self.nav = {}
        for key, label in self.NAV:
            row = tk.Frame(sb, bg=t["sidebar"], cursor="hand2")
            row.pack(fill="x", padx=self.px(12), pady=1)
            bar = tk.Frame(row, width=self.px(3), bg=t["sidebar"])
            bar.pack(side="left", fill="y")
            lab = tk.Label(row, text=label, font=self.f["nav"], anchor="w", padx=self.px(14),
                           pady=self.px(9), bg=t["sidebar"], fg=t["sidebar_text"], cursor="hand2")
            lab.pack(side="left", fill="x", expand=True)
            for w in (row, lab):
                w.bind("<Button-1>", lambda e, k=key: self.navigate(k))
                w.bind("<Enter>", lambda e, k=key: self._paint_nav(hover=k))
                w.bind("<Leave>", lambda e: self._paint_nav())
            self.nav[key] = (row, bar, lab)

        foot = tk.Frame(sb, bg=t["sidebar"])
        foot.pack(side="bottom", fill="x", padx=self.px(22), pady=self.px(20))
        tk.Label(foot, text="Free & open source", font=self.f["small_bold"], fg=t["sidebar_text"],
                 bg=t["sidebar"]).pack(anchor="w")
        tk.Label(foot, text=f"v{__version__} · {PLATFORM_NAMES[current_platform()]}",
                 font=self.f["small"], fg="#64748B", bg=t["sidebar"]).pack(anchor="w")

    def _paint_nav(self, hover=None):
        t = self.t
        for key, (row, bar, lab) in self.nav.items():
            active = key == self.page
            bg = t["sidebar_active"] if active or key == hover else t["sidebar"]
            row.config(bg=bg)
            lab.config(bg=bg, fg="#FFFFFF" if active else t["sidebar_text"],
                       font=self.f["body_bold"] if active else self.f["nav"])
            bar.config(bg=t["accent"] if active else bg)

    def navigate(self, key):
        if self.busy:
            self._set_status("Please wait until the current task finishes.")
            return
        self.page = key
        self.show(key)

    def show(self, page):
        for w in self.main.winfo_children():
            w.destroy()
        self._paint_nav()
        getattr(self, f"_page_{page}")()

    # ----- building blocks
    def _header(self, title, subtitle):
        t = self.t
        h = tk.Frame(self.main, bg=t["bg"])
        h.pack(fill="x", padx=self.px(30), pady=(self.px(26), self.px(14)))
        tk.Label(h, text=title, font=self.f["h1"], fg=t["text"], bg=t["bg"]).pack(anchor="w")
        tk.Label(h, text=subtitle, font=self.f["body"], fg=t["muted"], bg=t["bg"],
                 justify="left").pack(anchor="w", pady=(self.px(3), 0))

    def _card(self, parent, **kw):
        t = self.t
        return tk.Frame(parent, bg=t["surface"], highlightthickness=1,
                        highlightbackground=t["border"], highlightcolor=t["border"], **kw)

    def _stat(self, parent, col, title):
        t = self.t
        card = self._card(parent)
        card.grid(row=0, column=col, sticky="ew",
                  padx=(0 if col == 0 else self.px(8), 0 if col == 2 else self.px(8)))
        title_lbl = tk.Label(card, text=title, font=self.f["small"], fg=t["muted"], bg=t["surface"])
        title_lbl.pack(anchor="w", padx=self.px(18), pady=(self.px(14), 0))
        value = tk.Label(card, text="—", font=self.f["stat"], fg=t["text"], bg=t["surface"])
        value.pack(anchor="w", padx=self.px(18), pady=(self.px(2), self.px(14)))
        return title_lbl, value

    def _link(self, parent, text, command, bg=None):
        t = self.t
        lbl = tk.Label(parent, text=text, font=self.f["small_bold"], fg=t["accent"],
                       bg=bg or t["surface"], cursor="hand2")
        lbl.bind("<Button-1>", lambda e: command())
        return lbl

    def _dot(self, parent, color, bg, size=8):
        s = self.px(size)
        c = tk.Canvas(parent, width=s, height=s, bg=bg, highlightthickness=0, bd=0)
        c.create_oval(0, 0, s, s, fill=color, outline="")
        return c

    def _on_wheel(self, e):
        try:
            w = self.root.winfo_containing(e.x_root, e.y_root)
        except (KeyError, tk.TclError):
            return
        while w is not None and not isinstance(w, ScrollFrame):
            w = getattr(w, "master", None)
        if w is None:
            return
        if getattr(e, "num", None) in (4, 5):
            step = -1 if e.num == 4 else 1
        elif sys.platform == "darwin":
            step = -e.delta
        else:
            step = -int(e.delta / 120) or (-1 if e.delta > 0 else 1)
        w.scroll(step)

    # ================================================================ Cleaner page
    def _page_cleaner(self):
        t, m = self.t, self.main
        self._header("Custom Clean", "Choose what to clean, then click Analyze to preview it. "
                                     "Nothing is deleted until you confirm.")
        stats = tk.Frame(m, bg=t["bg"])
        stats.pack(fill="x", padx=self.px(30), pady=(0, self.px(16)))
        self.stat_space = self._stat(stats, 0, "Space you can free")
        self.stat_files = self._stat(stats, 1, "Files found")
        self.stat_items = self._stat(stats, 2, "Items selected")
        for i in range(3):
            stats.columnconfigure(i, weight=1, uniform="stat")

        footer = tk.Frame(m, bg=t["bg"])
        footer.pack(side="bottom", fill="x", padx=self.px(30), pady=(self.px(14), self.px(22)))
        self.clean_btn = FlatButton(footer, self, "Run Cleaner", self.on_clean, "primary")
        self.clean_btn.pack(side="right")
        self.scan_btn = FlatButton(footer, self, "Analyze", self.on_analyze, "secondary")
        self.scan_btn.pack(side="right", padx=(0, self.px(10)))
        status_box = tk.Frame(footer, bg=t["bg"])
        status_box.pack(side="left", fill="x", expand=True, padx=(0, self.px(28)))
        self.status = tk.Label(status_box, text="", font=self.f["small"], fg=t["muted"],
                               bg=t["bg"], anchor="w")
        self.status.pack(fill="x")
        self.progress = ttk.Progressbar(status_box, style="Sweep.Horizontal.TProgressbar",
                                        mode="determinate", maximum=1.0, value=0)
        self.progress.pack(fill="x", pady=(self.px(6), 0))

        body = tk.Frame(m, bg=t["bg"])
        body.pack(fill="both", expand=True, padx=self.px(30))
        left = self._card(body, width=self.px(320))
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        right = self._card(body)
        right.pack(side="left", fill="both", expand=True, padx=(self.px(16), 0))
        self._build_rule_list(left)
        self._build_results(right)
        self._set_status(getattr(self, "_last_status", "Ready. Pick items on the left and click Analyze."))
        self._refresh_cleaner()

    def _build_rule_list(self, card):
        t = self.t
        head = tk.Frame(card, bg=t["surface"])
        head.pack(fill="x", padx=self.px(18), pady=(self.px(16), self.px(4)))
        tk.Label(head, text="What to clean", font=self.f["h2"], fg=t["text"],
                 bg=t["surface"]).pack(side="left")
        self._link(head, "None", lambda: self._select_all(False)).pack(side="right")
        self._link(head, "All", lambda: self._select_all(True)).pack(side="right", padx=(0, self.px(12)))

        sf = ScrollFrame(card, self, t["surface"])
        sf.pack(fill="both", expand=True, padx=(self.px(18), self.px(4)), pady=(0, self.px(12)))
        self.checkboxes = []
        groups: dict = {}
        for r in self.visible_rules():
            groups.setdefault(r.category, []).append(r)
        for cat, rules in groups.items():
            hdr = tk.Frame(sf.inner, bg=t["surface"])
            hdr.pack(fill="x", pady=(self.px(12), self.px(4)))
            self._dot(hdr, CATEGORY_COLORS.get(cat, OTHER_CATEGORY), t["surface"]).pack(side="left")
            tk.Label(hdr, text=cat.upper(), font=self.f["tiny_bold"], fg=t["muted"],
                     bg=t["surface"]).pack(side="left", padx=(self.px(8), 0))
            for r in rules:
                tag = "optional" if not r.default_enabled else ("admin" if r.requires_admin else None)
                cb = CheckBox(sf.inner, self, r.name, self.vars[r.id], self._on_selection_changed, tag)
                cb.pack(fill="x", anchor="w", pady=self.px(5))
                tip = r.description + (f"\n\nNote: {r.warning}" if r.warning else "")
                if r.requires_admin:
                    tip += "\n\nRun OpenSweep as administrator to include this item."
                Tooltip(cb.label, tip, self)
                self.checkboxes.append(cb)

    def _build_results(self, card):
        t = self.t
        head = tk.Frame(card, bg=t["surface"])
        head.pack(fill="x", padx=self.px(18), pady=(self.px(16), self.px(6)))
        tk.Label(head, text="Results", font=self.f["h2"], fg=t["text"], bg=t["surface"]).pack(side="left")
        self.results_hint = tk.Label(head, text="", font=self.f["small"], fg=t["muted"], bg=t["surface"])
        self.results_hint.pack(side="right")
        self.results_area = ScrollFrame(card, self, t["surface"])
        self.results_area.pack(fill="both", expand=True, padx=(self.px(8), self.px(4)),
                               pady=(0, self.px(10)))

    def _select_all(self, on):
        if self.busy:
            return
        for r in self.visible_rules():
            self.vars[r.id].set(on)
        for cb in self.checkboxes:
            cb.draw()
        self._on_selection_changed()

    def _on_selection_changed(self):
        if self.results or self.cleaned:
            self.results, self.cleaned = [], []
            self._set_status("Selection changed. Click Analyze to refresh the results.")
        self._refresh_cleaner()

    def _refresh_cleaner(self):
        if self.page != "cleaner" or not self.main.winfo_exists():
            return
        t = self.t
        self.stat_items[1].config(text=str(len(self.selected_rules())))
        area = self.results_area
        area.clear()

        if self.cleaned:
            freed = sum(c.freed_bytes for c in self.cleaned)
            self.stat_space[0].config(text="Space freed")
            self.stat_space[1].config(text=human_size(freed), fg=t["accent"])
            self.stat_files[0].config(text="Files removed")
            self.stat_files[1].config(text=f"{sum(len(c.deleted) for c in self.cleaned):,}")
            self.results_hint.config(text="Cleaning complete")
            biggest = max((c.freed_bytes for c in self.cleaned), default=0) or 1
            for c in sorted(self.cleaned, key=lambda x: -x.freed_bytes):
                rule = self.rule_by_id.get(c.rule_id)
                detail = f"Cleaned · {len(c.deleted):,} files"
                color = None
                if c.failed:
                    detail += f" · {len(c.failed):,} in use, left alone"
                    color = t["warn"]
                self._result_row(rule.name if rule else c.rule_id, rule.category if rule else "",
                                 detail, human_size(c.freed_bytes), c.freed_bytes / biggest, color)
        elif self.results:
            ready = [r for r in self.results if not r.skipped_reason]
            total = sum(r.total_bytes for r in ready)
            self.stat_space[0].config(text="Space you can free")
            self.stat_space[1].config(text=human_size(total), fg=t["accent"])
            self.stat_files[0].config(text="Files found")
            self.stat_files[1].config(text=f"{sum(r.file_count for r in ready):,}")
            self.results_hint.config(text="Click an item to see its files")
            biggest = max((r.total_bytes for r in ready), default=0) or 1
            for r in sorted(self.results, key=lambda x: (x.skipped_reason is not None, -x.total_bytes)):
                if r.skipped_reason:
                    self._result_row(r.rule.name, r.rule.category, f"Skipped · {r.skipped_reason}",
                                     "—", None, t["warn"])
                    continue
                detail = f"{r.file_count:,} files"
                if r.errors:
                    detail += f" · {len(r.errors):,} couldn't be read"
                self._result_row(r.rule.name, r.rule.category, detail, human_size(r.total_bytes),
                                 r.total_bytes / biggest, None, lambda res=r: self.show_details(res))
        else:
            self.stat_space[0].config(text="Space you can free")
            self.stat_space[1].config(text="—", fg=t["text"])
            self.stat_files[0].config(text="Files found")
            self.stat_files[1].config(text="—")
            self.results_hint.config(text="")
            self._empty_state(area.inner)
        self._update_buttons()
        # Rows were added after the last resize; re-measure so the scrollbar appears.
        self.root.after(40, lambda: area.winfo_exists() and area._sync())

    def _empty_state(self, parent):
        t = self.t
        box = tk.Frame(parent, bg=t["surface"])
        box.pack(expand=True, pady=self.px(70))
        if "icon-64" in self.images:
            tk.Label(box, image=self.images["icon-64"], bg=t["surface"]).pack()
        tk.Label(box, text="Ready when you are", font=self.f["h2"], fg=t["text"],
                 bg=t["surface"]).pack(pady=(self.px(14), self.px(4)))
        tk.Label(box, text="Click Analyze to see how much space you can free.\n"
                           "You'll review everything before anything is deleted.",
                 font=self.f["body"], fg=t["muted"], bg=t["surface"], justify="center").pack()

    def _result_row(self, name, category, detail, size_text, fraction, detail_color=None,
                    on_click=None):
        t, inner = self.t, self.results_area.inner
        if inner.winfo_children():
            tk.Frame(inner, height=1, bg=t["border"]).pack(fill="x", padx=self.px(12))
        row = tk.Frame(inner, bg=t["surface"], cursor="hand2" if on_click else "")
        row.pack(fill="x", padx=self.px(4))
        top = tk.Frame(row, bg=t["surface"])
        top.pack(fill="x", padx=self.px(12), pady=(self.px(11), 0))
        color = CATEGORY_COLORS.get(category, OTHER_CATEGORY)
        dot = self._dot(top, color, t["surface"])
        dot.pack(side="left")
        name_lbl = tk.Label(top, text=name, font=self.f["body_bold"], fg=t["text"], bg=t["surface"])
        name_lbl.pack(side="left", padx=(self.px(10), 0))
        size_lbl = tk.Label(top, text=size_text, font=self.f["body_bold"], fg=t["text"], bg=t["surface"])
        size_lbl.pack(side="right")
        sub = tk.Label(row, text=detail, font=self.f["small"], fg=detail_color or t["muted"],
                       bg=t["surface"], anchor="w")
        sub.pack(fill="x", padx=(self.px(30), self.px(12)), pady=(self.px(1), 0))
        widgets = [row, top, dot, name_lbl, size_lbl, sub]
        if fraction is not None:
            bar = tk.Canvas(row, height=self.px(6), bg=t["surface"], highlightthickness=0, bd=0)
            bar.pack(fill="x", padx=(self.px(30), self.px(12)), pady=(self.px(7), self.px(12)))

            def draw(_=None, bar=bar):
                bar.delete("all")
                w, h = bar.winfo_width(), self.px(6)
                if w <= 1:
                    return
                round_rect(bar, 0, 0, w, h, h / 2, fill=t["track"], outline="")
                if fraction > 0:
                    round_rect(bar, 0, 0, max(h, w * fraction), h, h / 2, fill=color, outline="")
            bar.bind("<Configure>", draw)
            widgets.append(bar)
        else:
            tk.Frame(row, height=self.px(10), bg=t["surface"]).pack()
        if on_click:
            def paint(bg):
                for w in widgets:
                    w.config(bg=bg)
            for w in widgets:
                w.bind("<Enter>", lambda e: paint(t["surface2"]))
                w.bind("<Leave>", lambda e: paint(t["surface"]))
                w.bind("<Button-1>", lambda e: on_click())

    def _update_buttons(self):
        if not hasattr(self, "scan_btn") or not self.scan_btn.winfo_exists():
            return
        can_clean = any(not r.skipped_reason and r.file_count for r in self.results)
        self.scan_btn.set_enabled(not self.busy and bool(self.selected_rules()))
        self.clean_btn.set_enabled(not self.busy and can_clean)

    def _set_status(self, text):
        self._last_status = text
        if getattr(self, "status", None) is not None and self.status.winfo_exists():
            self.status.config(text=text)

    def _set_busy(self, on, text=None):
        self.busy = on
        self.root.config(cursor="watch" if on else "")
        if text:
            self._set_status(text)
        if on and self.progress.winfo_exists():
            self.progress.config(value=0)
        self._update_buttons()

    # ----- actions
    def on_analyze(self):
        rules = self.selected_rules()
        if self.busy or not rules:
            return
        self.results, self.cleaned = [], []
        self._refresh_cleaner()
        self._set_busy(True, f"Analyzing {len(rules)} item(s)…")
        force = self.settings["force"]

        def work():
            try:
                variables = path_vars()
                running = set() if force else running_processes()
                out = []
                for i, r in enumerate(rules):
                    self.q.put(("progress", i / len(rules), f"Scanning {r.name}…"))
                    out.append(scan_rule(r, variables=variables, running=running, force=force))
                self.q.put(("scanned", out))
            except Exception as e:  # noqa: BLE001 - report anything to the user
                self.q.put(("error", f"Analysis failed: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def on_clean(self):
        todo = [r for r in self.results if not r.skipped_reason and r.file_count]
        if self.busy or not todo:
            return
        files = sum(r.file_count for r in todo)
        size = sum(r.total_bytes for r in todo)
        msg = f"Permanently delete {files:,} files ({human_size(size)}) from {len(todo)} item(s)?"
        warnings = [r.rule.warning for r in todo if r.rule.warning]
        if warnings:
            msg += "\n\n" + "\n".join(f"• {w}" for w in warnings)
        msg += "\n\nFiles that are in use will be skipped automatically."
        if not messagebox.askyesno("Confirm clean", msg, icon="warning", parent=self.root):
            return
        self._set_busy(True, "Cleaning…")

        def work():
            try:
                out = []
                for i, r in enumerate(todo):
                    self.q.put(("progress", i / len(todo), f"Cleaning {r.rule.name}…"))
                    out.append(clean(r))
                self.q.put(("cleaned", out))
            except Exception as e:  # noqa: BLE001
                self.q.put(("error", f"Cleaning failed: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                kind, *payload = self.q.get_nowait()
                if kind == "progress":
                    frac, text = payload
                    self.progress.config(value=frac)
                    self._set_status(text)
                elif kind == "scanned":
                    self.results = payload[0]
                    self._finish_scan()
                elif kind == "cleaned":
                    self.cleaned, self.results = payload[0], []
                    self._finish_clean()
                elif kind == "error":
                    self._set_busy(False, payload[0])
                    messagebox.showerror("OpenSweep", payload[0], parent=self.root)
        except queue.Empty:
            pass
        self.root.after(60, self._poll)

    def _finish_scan(self):
        ready = [r for r in self.results if not r.skipped_reason]
        skipped = len(self.results) - len(ready)
        total = sum(r.total_bytes for r in ready)
        text = f"Analysis complete. {human_size(total)} can be freed."
        if skipped:
            text += f" {skipped} item(s) skipped."
        self.progress.config(value=1.0)
        self.busy = False
        self.root.config(cursor="")
        self._set_status(text)
        self._refresh_cleaner()

    def _finish_clean(self):
        freed = sum(c.freed_bytes for c in self.cleaned)
        failed = sum(len(c.failed) for c in self.cleaned)
        append_history({
            "time": time.strftime("%Y-%m-%d %H:%M"),
            "freed_bytes": freed,
            "files": sum(len(c.deleted) for c in self.cleaned),
            "items": [self.rule_by_id[c.rule_id].name for c in self.cleaned if c.rule_id in self.rule_by_id],
            "skipped": failed,
        })
        self.progress.config(value=1.0)
        self.busy = False
        self.root.config(cursor="")
        text = f"Done! Freed {human_size(freed)}."
        if failed:
            text += f" {failed:,} file(s) were in use and were left alone."
        self._set_status(text)
        self._refresh_cleaner()

    # ----- details window
    def show_details(self, res):
        t = self.t
        win = tk.Toplevel(self.root)
        win.title(f"{res.rule.name} · OpenSweep")
        win.configure(bg=t["bg"])
        win.geometry(f"{self.px(780)}x{self.px(520)}")
        win.minsize(self.px(560), self.px(360))
        win.transient(self.root)

        head = tk.Frame(win, bg=t["bg"])
        head.pack(fill="x", padx=self.px(22), pady=(self.px(18), self.px(10)))
        tk.Label(head, text=res.rule.name, font=self.f["h2"], fg=t["text"], bg=t["bg"]).pack(anchor="w")
        summary = f"{res.file_count:,} files · {human_size(res.total_bytes)} · {res.rule.description}"
        tk.Label(head, text=summary, font=self.f["small"], fg=t["muted"], bg=t["bg"],
                 wraplength=self.px(720), justify="left").pack(anchor="w", pady=(self.px(3), 0))

        foot = tk.Frame(win, bg=t["bg"])
        foot.pack(side="bottom", fill="x", padx=self.px(22), pady=self.px(16))
        card = self._card(win)
        card.pack(fill="both", expand=True, padx=self.px(22))

        if res.rule.special:
            tk.Label(card, text="This item is emptied through the operating system, so individual "
                                "files aren't listed.", font=self.f["body"], fg=t["muted"],
                     bg=t["surface"], wraplength=self.px(600)).pack(expand=True)
            tree = None
        else:
            tree = ttk.Treeview(card, columns=("path", "size"), show="headings", selectmode="browse")
            tree.heading("path", text="File", anchor="w")
            tree.heading("size", text="Size", anchor="e")
            tree.column("path", anchor="w", width=self.px(560))
            tree.column("size", anchor="e", width=self.px(100), stretch=False)
            vsb = ttk.Scrollbar(card, orient="vertical", command=tree.yview,
                                style="Sweep.Vertical.TScrollbar")
            tree.configure(yscrollcommand=vsb.set)
            vsb.pack(side="right", fill="y")
            tree.pack(fill="both", expand=True)
            limit = 2000
            files = sorted(res.files, key=lambda x: -x[1])
            for path, size in files[:limit]:
                tree.insert("", "end", values=(str(path), human_size(size)))
            note = (f"Showing the largest {limit:,} of {len(files):,} files." if len(files) > limit
                    else "Largest files first.")
            tk.Label(foot, text=note, font=self.f["small"], fg=t["muted"], bg=t["bg"]).pack(side="left")

        def open_selected():
            if tree is not None and tree.selection():
                open_path(Path(tree.item(tree.selection()[0], "values")[0]).parent)
            elif res.roots:
                open_path(res.roots[0])

        FlatButton(foot, self, "Close", win.destroy, "secondary").pack(side="right")
        if res.roots:
            FlatButton(foot, self, "Open folder", open_selected, "secondary").pack(
                side="right", padx=(0, self.px(10)))

    # ================================================================ History page
    def _page_history(self):
        t, m = self.t, self.main
        self._header("History", "Every clean on this computer. Only totals are kept, never file names.")
        history = load_history()
        stats = tk.Frame(m, bg=t["bg"])
        stats.pack(fill="x", padx=self.px(30), pady=(0, self.px(16)))
        total = self._stat(stats, 0, "Total space freed")
        count = self._stat(stats, 1, "Cleans")
        last = self._stat(stats, 2, "Last clean")
        for i in range(3):
            stats.columnconfigure(i, weight=1, uniform="stat")
        total[1].config(text=human_size(sum(int(h.get("freed_bytes", 0)) for h in history)),
                        fg=t["accent"] if history else t["text"])
        count[1].config(text=str(len(history)))
        last[1].config(text=history[-1].get("time", "—").split(" ")[0] if history else "—")

        footer = tk.Frame(m, bg=t["bg"])
        footer.pack(side="bottom", fill="x", padx=self.px(30), pady=(self.px(14), self.px(22)))
        card = self._card(m)
        card.pack(fill="both", expand=True, padx=self.px(30))
        if not history:
            tk.Label(card, text="No cleans yet. Your history will appear here.", font=self.f["body"],
                     fg=t["muted"], bg=t["surface"]).pack(expand=True)
            return
        tree = ttk.Treeview(card, columns=("when", "freed", "files", "items"), show="headings")
        for col, text, width, anchor in (("when", "When", 150, "w"), ("freed", "Space freed", 110, "e"),
                                         ("files", "Files", 90, "e"), ("items", "Items", 420, "w")):
            tree.heading(col, text=text, anchor=anchor)
            tree.column(col, width=self.px(width), anchor=anchor, stretch=col == "items")
        for h in reversed(history):
            tree.insert("", "end", values=(h.get("time", ""), human_size(int(h.get("freed_bytes", 0))),
                                           f"{int(h.get('files', 0)):,}", ", ".join(h.get("items", []))))
        vsb = ttk.Scrollbar(card, orient="vertical", command=tree.yview, style="Sweep.Vertical.TScrollbar")
        tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        tree.pack(fill="both", expand=True, padx=(self.px(6), 0), pady=self.px(6))

        def do_clear():
            if messagebox.askyesno("Clear history", "Remove all history entries?", parent=self.root):
                clear_history()
                self.show("history")
        FlatButton(footer, self, "Clear history", do_clear, "secondary").pack(side="right")

    # ================================================================ Settings page
    def _page_settings(self):
        t, m = self.t, self.main
        self._header("Settings", "Changes are saved automatically.")
        card = self._card(m)
        card.pack(fill="x", padx=self.px(30))
        rows = [
            ("Dark mode", "Switch between a light and a dark look.",
             self.settings["theme"] == "dark",
             lambda v: self._set_setting("theme", "dark" if v else "light", rebuild=True)),
            ("Show optional items", "Adds deeper cleaning options that are off by default, "
             "such as all macOS application caches.", self.settings["show_optional"],
             lambda v: self._set_setting("show_optional", v, reset=True)),
            ("Clean caches of open browsers", "Normally a browser's cache is skipped while that "
             "browser is running. If you turn this on, restart the browser after cleaning.",
             self.settings["force"], lambda v: self._set_setting("force", v, reset=True)),
        ]
        for i, (title, desc, value, cb) in enumerate(rows):
            if i:
                tk.Frame(card, height=1, bg=t["border"]).pack(fill="x", padx=self.px(20))
            row = tk.Frame(card, bg=t["surface"])
            row.pack(fill="x", padx=self.px(20), pady=self.px(16))
            Switch(row, self, value, cb, t["surface"]).pack(side="right", padx=(self.px(20), 0))
            text = tk.Frame(row, bg=t["surface"])
            text.pack(side="left", fill="x", expand=True)
            tk.Label(text, text=title, font=self.f["body_bold"], fg=t["text"], bg=t["surface"]).pack(anchor="w")
            tk.Label(text, text=desc, font=self.f["small"], fg=t["muted"], bg=t["surface"],
                     wraplength=self.px(560), justify="left").pack(anchor="w", pady=(self.px(2), 0))

        card2 = self._card(m)
        card2.pack(fill="x", padx=self.px(30), pady=(self.px(16), 0))
        row = tk.Frame(card2, bg=t["surface"])
        row.pack(fill="x", padx=self.px(20), pady=self.px(16))
        FlatButton(row, self, "Open folder", lambda: self._open_data_dir(), "secondary").pack(side="right")
        text = tk.Frame(row, bg=t["surface"])
        text.pack(side="left", fill="x", expand=True)
        tk.Label(text, text="App data", font=self.f["body_bold"], fg=t["text"], bg=t["surface"]).pack(anchor="w")
        tk.Label(text, text=f"Settings and history are stored in {data_dir()}", font=self.f["small"],
                 fg=t["muted"], bg=t["surface"], wraplength=self.px(560), justify="left").pack(anchor="w")

    def _open_data_dir(self):
        d = data_dir()
        d.mkdir(parents=True, exist_ok=True)
        open_path(d)

    def _set_setting(self, key, value, rebuild=False, reset=False):
        self.settings[key] = value
        save_settings(self.settings)
        if reset:
            self.results, self.cleaned = [], []
            self._last_status = "Settings changed. Click Analyze to refresh the results."
        if rebuild:
            self.build()

    # ================================================================ About page
    def _page_about(self):
        t, m = self.t, self.main
        self._header("About", "A transparent, safety-first system cleaner.")
        card = self._card(m)
        card.pack(fill="x", padx=self.px(30))
        top = tk.Frame(card, bg=t["surface"])
        top.pack(fill="x", padx=self.px(24), pady=(self.px(22), self.px(8)))
        if "icon-64" in self.images:
            tk.Label(top, image=self.images["icon-64"], bg=t["surface"]).pack(side="left")
        info = tk.Frame(top, bg=t["surface"])
        info.pack(side="left", padx=(self.px(16), 0))
        tk.Label(info, text="OpenSweep", font=self.f["h1"], fg=t["text"], bg=t["surface"]).pack(anchor="w")
        tk.Label(info, text=f"Version {__version__} · MIT License · No ads, no tracking",
                 font=self.f["small"], fg=t["muted"], bg=t["surface"]).pack(anchor="w")

        tk.Label(card, text="Our safety promise", font=self.f["body_bold"], fg=t["text"],
                 bg=t["surface"]).pack(anchor="w", padx=self.px(24), pady=(self.px(14), self.px(6)))
        for line in ("You always see what will be removed before anything is deleted.",
                     "Personal folders, system folders and your passwords, cookies and history are never touched.",
                     "Shortcuts and links are never followed, so files elsewhere stay safe.",
                     "Files that are in use are skipped, never forced.",
                     "The code is open, so anyone can check exactly what OpenSweep does."):
            r = tk.Frame(card, bg=t["surface"])
            r.pack(fill="x", padx=self.px(24), pady=self.px(3))
            self._dot(r, t["accent"], t["surface"], 6).pack(side="left", pady=(self.px(2), 0))
            tk.Label(r, text=line, font=self.f["body"], fg=t["text"], bg=t["surface"],
                     wraplength=self.px(640), justify="left").pack(side="left", padx=(self.px(10), 0))
        btns = tk.Frame(card, bg=t["surface"])
        btns.pack(fill="x", padx=self.px(24), pady=(self.px(18), self.px(22)))
        FlatButton(btns, self, "View on GitHub", lambda: webbrowser.open(PROJECT_URL), "primary").pack(side="left")
        FlatButton(btns, self, "Report a problem", lambda: webbrowser.open(PROJECT_URL + "/issues"),
                   "secondary").pack(side="left", padx=(self.px(10), 0))

    # ----- window
    def on_close(self):
        if self.busy and not messagebox.askyesno(
                "OpenSweep", "A task is still running. Quit anyway?", parent=self.root):
            return
        self.root.destroy()


def _prepare_windows():
    """Crisp text on high-DPI screens and our own icon in the taskbar."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("OpenSweep.Cleaner")
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001 - older Windows
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:  # noqa: BLE001
        pass


def run(rules):
    _prepare_windows()
    root = tk.Tk()
    root.title("OpenSweep")
    scale = max(1.0, root.winfo_fpixels("1i") / 96)
    w, h = int(1120 * scale), int(740 * scale)
    w, h = min(w, root.winfo_screenwidth() - 40), min(h, root.winfo_screenheight() - 80)
    x, y = (root.winfo_screenwidth() - w) // 2, max(0, (root.winfo_screenheight() - h) // 2 - 20)
    root.geometry(f"{w}x{h}+{x}+{y}")
    root.minsize(int(960 * scale), int(640 * scale))
    app = App(root, rules)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
