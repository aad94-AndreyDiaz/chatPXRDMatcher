"""
pxrd_frontend/views/help.py
============================================================
HelpMixin: a small "?" button for the top bar. Hovering over it shows
a "Help" tooltip; clicking it opens a Help window containing a
bibliography of every database the cached structures come from.
Mixed into PXRDMatcherApp (pxrd_frontend/app/window.py).

HOW TO EDIT THE TEXT
--------------------
Every piece of user-visible text lives in the "EDITABLE TEXT" section
directly below. You should never need to touch the code underneath it
to change wording:

  * Button / window labels ......... the plain string constants
  * Intro paragraph ................ HELP_INTRO_TEXT
  * Bibliography entries ........... the BIBLIOGRAPHY list; each entry
                                     is one database. To add a database,
                                     copy an entry block and fill it in.
                                     To remove one, delete its block.

Fields in each bibliography entry:
  tags        the short prefixes used in cached structure names
              (e.g. "OQMD_structure_123" -> tag "OQMD")
  full_name   the database's full name
  description what the database is / what it contributes
  citation    the reference to cite
  url         the database's website

NOT INCLUDED YET: a link from the Help window to the site's help
pages. See the marked spot in _open_help_window when you're ready.
============================================================
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk


# ============================================================
# EDITABLE TEXT  (all wording lives here -- edit freely)
# ============================================================

# --- Button + tooltip -----------------------------------------------------
HELP_BUTTON_LABEL = "?"
HELP_BUTTON_TOOLTIP = "Help"

# --- Help window ----------------------------------------------------------
HELP_WINDOW_TITLE = "Help"
HELP_WINDOW_HEADING = "Data Sources"
HELP_CLOSE_BUTTON_LABEL = "Close"

# Shown at the top of the Help window, above the bibliography.
HELP_INTRO_TEXT = (
    "[Intro placeholder] Explain here where the cached structures come "
    "from, how the simulated patterns were generated, and how structure "
    "names map to the databases listed below."
)

# Heading shown above the list of databases.
BIBLIOGRAPHY_HEADING = "Bibliography"

# Labels printed in front of each field of a bibliography entry.
LABEL_TAGS = "Tag(s) in structure names: "
LABEL_DESCRIPTION = "Description: "
LABEL_CITATION = "Citation: "
LABEL_URL = "Website: "

# --- Bibliography entries -------------------------------------------------
# One dict per database. The tags come from CONVERSION_KEY_PREFIXES in
# pxrd_backend/chemistry/composition.py.
BIBLIOGRAPHY = [
    {
        "tags": "MP, MP_mp, MP_mv, MP_unknown, MP_other",
        "full_name": "Materials Project",
        "description": "[Description placeholder]",
        "citation": "[Citation placeholder]",
        "url": "https://materialsproject.org",
    },
    {
        "tags": "OQMD",
        "full_name": "Open Quantum Materials Database",
        "description": "[Description placeholder]",
        "citation": "[Citation placeholder]",
        "url": "https://oqmd.org",
    },
    {
        "tags": "AFLOW",
        "full_name": "AFLOW (Automatic FLOW for Materials Discovery)",
        "description": "[Description placeholder]",
        "citation": "[Citation placeholder]",
        "url": "https://aflowlib.org",
    },
    {
        "tags": "AFLOW_ICSD",
        "full_name": "AFLOW entries derived from the Inorganic Crystal Structure Database (ICSD)",
        "description": "[Description placeholder]",
        "citation": "[Citation placeholder]",
        "url": "https://aflowlib.org",
    },
    {
        "tags": "COD",
        "full_name": "Crystallography Open Database",
        "description": "[Description placeholder]",
        "citation": "[Citation placeholder]",
        "url": "https://www.crystallography.net/cod/",
    },
    {
        "tags": "RRUFF",
        "full_name": "RRUFF Project Database of Minerals",
        "description": "[Description placeholder]",
        "citation": "[Citation placeholder]",
        "url": "https://rruff.info",
    },
    {
        "tags": "MC3D",
        "full_name": "Materials Cloud Three-Dimensional Crystals Database",
        "description": "[Description placeholder]",
        "citation": "[Citation placeholder]",
        "url": "https://www.materialscloud.org",
    },
    {
        "tags": "MC2D",
        "full_name": "Materials Cloud Two-Dimensional Crystals Database",
        "description": "[Description placeholder]",
        "citation": "[Citation placeholder]",
        "url": "https://www.materialscloud.org",
    },
    {
        "tags": "AlexConvHull, Alex1D, Alex2D, Alex3D",
        "full_name": "Alexandria Materials Database",
        "description": "[Description placeholder -- explain what the ConvHull / 1D / 2D / 3D subsets are]",
        "citation": "[Citation placeholder]",
        "url": "https://alexandria.icams.rub.de",
    },
    {
        "tags": "(composition list)",
        "full_name": "Composition CSV (cif_composition_list.csv)",
        "description": "[Description placeholder -- how the composition list was built]",
        "citation": "[Citation placeholder]",
        "url": "",
    },
]


# ============================================================
# CODE  (no wording below this line)
# ============================================================


class _Tooltip:
    """Minimal hover tooltip: appears after a short delay when the
    pointer rests on `widget`, disappears when it leaves or is clicked."""

    DELAY_MS = 400

    def __init__(self, widget: tk.Widget, text: str):
        self.widget = widget
        self.text = text
        self._after_id = None
        self._tip = None

        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, event=None):
        self._cancel()
        self._after_id = self.widget.after(self.DELAY_MS, self._show)

    def _cancel(self):
        if self._after_id is not None:
            self.widget.after_cancel(self._after_id)
            self._after_id = None

    def _show(self):
        if self._tip is not None:
            return

        x = self.widget.winfo_rootx() + 4
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4

        self._tip = tk.Toplevel(self.widget)
        self._tip.wm_overrideredirect(True)
        self._tip.wm_geometry(f"+{x}+{y}")

        tk.Label(
            self._tip,
            text=self.text,
            background="#ffffe0",
            foreground="#000000",
            relief=tk.SOLID,
            borderwidth=1,
            padx=4,
            pady=1,
        ).pack()

    def _hide(self, event=None):
        self._cancel()
        if self._tip is not None:
            self._tip.destroy()
            self._tip = None


class HelpMixin:
    def _build_help_button(self, parent, column: int):
        """Create the '?' button in `parent`'s grid at `column`."""
        self.help_button = ttk.Button(
            parent,
            text=HELP_BUTTON_LABEL,
            width=3,
            command=self._open_help_window,
        )
        self.help_button.grid(row=0, column=column, padx=(0, 4))

        self._help_tooltip = _Tooltip(self.help_button, HELP_BUTTON_TOOLTIP)
        self._help_window = None

    def _open_help_window(self):
        # Reuse the existing window if it's already open.
        if self._help_window is not None and self._help_window.winfo_exists():
            self._help_window.deiconify()
            self._help_window.lift()
            self._help_window.focus_set()
            return

        win = tk.Toplevel(self.root)
        win.title(HELP_WINDOW_TITLE)
        win.geometry("760x640")
        self._help_window = win

        outer = ttk.Frame(win, padding=8)
        outer.pack(fill=tk.BOTH, expand=True)

        text = tk.Text(
            outer,
            wrap=tk.WORD,
            padx=10,
            pady=10,
            borderwidth=0,
            highlightthickness=0,
        )
        scroll = ttk.Scrollbar(outer, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)

        text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

        text.tag_configure("heading", font=("TkDefaultFont", 14, "bold"), spacing3=6)
        text.tag_configure("subheading", font=("TkDefaultFont", 11, "bold"), spacing1=10, spacing3=4)
        text.tag_configure("name", font=("TkDefaultFont", 10, "bold"), spacing1=10)
        text.tag_configure("label", font=("TkDefaultFont", 10, "bold"))
        text.tag_configure("body", font=("TkDefaultFont", 10), lmargin1=12, lmargin2=12)

        text.insert(tk.END, HELP_WINDOW_HEADING + "\n", "heading")
        text.insert(tk.END, HELP_INTRO_TEXT + "\n", "body")

        # ------------------------------------------------------------
        # SITE HELP LINK: intentionally not included yet. When the
        # site's help pages exist, add the link/button here (e.g. a
        # ttk.Button that calls webbrowser.open(SITE_HELP_URL), with
        # SITE_HELP_URL and its label added to EDITABLE TEXT above).
        # ------------------------------------------------------------

        text.insert(tk.END, "\n" + BIBLIOGRAPHY_HEADING + "\n", "subheading")

        for entry in BIBLIOGRAPHY:
            text.insert(tk.END, entry["full_name"] + "\n", "name")

            for label, key in (
                (LABEL_TAGS, "tags"),
                (LABEL_DESCRIPTION, "description"),
                (LABEL_CITATION, "citation"),
                (LABEL_URL, "url"),
            ):
                value = entry.get(key, "")
                if not value:
                    continue
                text.insert(tk.END, label, ("label", "body"))
                text.insert(tk.END, value + "\n", "body")

        text.configure(state=tk.DISABLED)

        ttk.Button(
            win,
            text=HELP_CLOSE_BUTTON_LABEL,
            command=win.destroy,
        ).pack(side=tk.BOTTOM, pady=(0, 8))
