"""Desktop Sources & Acknowledgements window, using the shared source catalog."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
import webbrowser

from pxrd_frontend.components.tooltip import Tooltip
from pxrd_frontend.source_catalog import (
    DATABASES, FUNDING_NOTE, PROCESSING_NOTE, SNAPSHOT_NOTE, SOURCES, TOTAL,
)

HELP_BUTTON_LABEL = "?"
HELP_BUTTON_TOOLTIP = "Sources & acknowledgements"
HELP_WINDOW_TITLE = "Sources & acknowledgements"
HELP_CLOSE_BUTTON_LABEL = "Close"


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

        self._help_tooltip = Tooltip(self.help_button, HELP_BUTTON_TOOLTIP)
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

        text.tag_configure("link", foreground="#175eac", underline=True)
        text.tag_configure("count", font=("TkFixedFont", 10))
        link_number = 0

        def link(label, url):
            nonlocal link_number
            link_number += 1
            tag = f"url-{link_number}"
            text.insert(tk.END, label, ("link", tag))
            text.tag_bind(tag, "<Button-1>", lambda _event, target=url: webbrowser.open(target))
            text.tag_bind(tag, "<Enter>", lambda _event: text.configure(cursor="hand2"))
            text.tag_bind(tag, "<Leave>", lambda _event: text.configure(cursor=""))

        text.insert(tk.END, "Data sources – Inorganic compounds\n", "heading")
        text.insert(tk.END, f"{TOTAL:,} reference entries · {len(SOURCES)} prefixes · {len(DATABASES)} source groups\n", "name")
        text.insert(tk.END, SNAPSHOT_NOTE + "\n\n", "body")
        text.insert(tk.END, f"{'Prefix':<17}{'Structures':>14}{'Share':>11}\n", "count")
        for tag, group, count in SOURCES:
            text.insert(tk.END, f"{tag:<17}{count:>14,}{count / TOTAL:>10.2%}\n", "count")
        text.insert(tk.END, f"{'Total':<17}{TOTAL:>14,}{'100%':>11}\n", "count")
        text.insert(tk.END, "\nBibliography\n", "heading")

        for group, database in DATABASES.items():
            tags = [tag for tag, key, _ in SOURCES if key == group]
            count = sum(count for _, key, count in SOURCES if key == group)
            text.insert(tk.END, database["name"] + "\n", "subheading")
            text.insert(tk.END, f"{', '.join(tags)} · {count:,} entries\n", "body")
            link("Source website", database["url"])
            text.insert(tk.END, "\n")
            for authors, title, publication, doi in database["refs"]:
                text.insert(tk.END, title + "\n", "name")
                text.insert(tk.END, authors + ". " + publication + ".\n", "body")
                if doi:
                    link("DOI: " + doi, "https://doi.org/" + doi)
                    text.insert(tk.END, "\n")
            for label, url in database.get("links", ()):
                link(label, url)
                text.insert(tk.END, "\n")
            if database.get("note"):
                text.insert(tk.END, database["note"] + "\n", "body")
            text.insert(tk.END, "\n")

        text.insert(tk.END, "Funding & acknowledgements\n", "heading")
        text.insert(tk.END, PROCESSING_NOTE + "\n", "body")
        text.insert(tk.END, "We acknowledge the researchers, maintainers and contributors of the reference datasets listed above.\n", "body")
        text.insert(tk.END, FUNDING_NOTE + "\n", "body")

        text.configure(state=tk.DISABLED)

        ttk.Button(
            win,
            text=HELP_CLOSE_BUTTON_LABEL,
            command=win.destroy,
        ).pack(side=tk.BOTTOM, pady=(0, 8))
