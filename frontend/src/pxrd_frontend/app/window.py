"""
pxrd_frontend/app/window.py
============================================================
GUI core
PXRDMatcherApp: the Tkinter application shell -- window setup, the
top experimental-file/run bar, background worker-thread management,
and the message-queue poll loop. The Settings tab, Results/Plot tab,
figure/CSV export logic, and Help window live in the SettingsMixin,
ResultsMixin, ExportMixin, and HelpMixin classes (pxrd_frontend/views/settings.py,
pxrd_frontend/views/results.py, pxrd_frontend/services/export.py, pxrd_frontend/views/help.py) mixed in
below.
============================================================
"""

from __future__ import annotations

from dataclasses import replace
import queue
import threading
import traceback
from pathlib import Path
from pxrd_backend.config.paths import resolve_project_path
from typing import Optional

import numpy as np

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

import matplotlib
matplotlib.use("TkAgg")

from pxrd_backend.config.settings import MatchConfig
from pxrd_frontend.config.runtime_defaults import load_runtime_defaults
from pxrd_frontend.services.export import ExportMixin
from pxrd_frontend.services.reference_search import ReferenceSearchMixin
from pxrd_frontend.views.help import HelpMixin
from pxrd_frontend.views.results import ResultsMixin
from pxrd_frontend.views.settings import SettingsMixin
from pxrd_backend.matching.pipeline import PipelineResult, run_matching_pipeline


class PXRDMatcherApp(SettingsMixin, ResultsMixin, ExportMixin, HelpMixin, ReferenceSearchMixin):
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("PXRD Cache Matcher")
        self.root.geometry("1280x900")

        self.runtime_defaults = load_runtime_defaults()
        self.cfg = self.runtime_defaults.match
        self.msg_queue: "queue.Queue" = queue.Queue()
        self.worker_thread: Optional[threading.Thread] = None

        # The most recent run is retained here for compatibility with the
        # original single-run workflow. All perturbation runs are also kept
        # separately in self.run_views.
        self.result: Optional[PipelineResult] = None
        self.run_views: list[dict] = []

        # Plot display toggles are shared by all run tabs.
        self.y_axis_mode = tk.StringVar(value=self.runtime_defaults.desktop["y_axis_mode"])
        self.x_axis_mode = tk.StringVar(value=self.runtime_defaults.desktop["x_axis_mode"])

        self._build_widgets()
        for warning in self.runtime_defaults.warnings:
            self._append_log(warning)
        self.root.after(100, self._poll_queue)
        self.root.after_idle(self._start_initial_reference_searches)

    # ---------------- UI construction ----------------

    def _build_widgets(self):
        top = ttk.Frame(self.root, padding=8)
        top.pack(side=tk.TOP, fill=tk.X)

        ttk.Label(top, text="Experimental pattern file:").grid(
            row=0, column=0, sticky="w"
        )
        self.exp_path_var = tk.StringVar(value=self.runtime_defaults.desktop["experimental_file"])
        ttk.Entry(
            top, textvariable=self.exp_path_var, width=80
        ).grid(row=0, column=1, sticky="we", padx=4)
        ttk.Button(
            top, text="Browse...", command=self._browse_exp_file
        ).grid(row=0, column=2, padx=4)

        self.run_button = ttk.Button(
            top, text="Run Matching", command=self._on_run
        )
        self.run_button.grid(row=0, column=3, padx=8)

        # Help "?" button (hover = tooltip, click = Help window).
        # Defined in pxrd_frontend/views/help.py.
        self._build_help_button(top, column=4)

        top.columnconfigure(1, weight=1)

        progress_frame = ttk.Frame(self.root, padding=(8, 0, 8, 8))
        progress_frame.pack(side=tk.TOP, fill=tk.X)

        self.progress = ttk.Progressbar(
            progress_frame,
            orient="horizontal",
            mode="determinate",
        )
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.status_var = tk.StringVar(value="Idle.")
        ttk.Label(
            progress_frame,
            textvariable=self.status_var,
            width=55,
        ).pack(side=tk.LEFT, padx=8)

        notebook = ttk.Notebook(self.root)
        notebook.pack(
            side=tk.TOP,
            fill=tk.BOTH,
            expand=True,
            padx=8,
            pady=(0, 8),
        )

        self.settings_tab = ttk.Frame(notebook, padding=8)
        self.log_tab = ttk.Frame(notebook, padding=8)
        self.results_tab = ttk.Frame(notebook, padding=8)

        notebook.add(self.settings_tab, text="Settings")
        notebook.add(self.log_tab, text="Log")
        notebook.add(self.results_tab, text="Results / Plot")

        self._build_settings_tab()
        self._build_log_tab()
        self._build_results_tab()


    # ---------------- log tab ----------------

    def _build_log_tab(self):
        self.log_text = scrolledtext.ScrolledText(
            self.log_tab,
            wrap=tk.WORD,
            height=30,
            state=tk.DISABLED,
        )
        self.log_text.pack(fill=tk.BOTH, expand=True)


    # ---------------- browse helpers ----------------

    def _browse_exp_file(self):
        path = filedialog.askopenfilename(
            title="Select experimental pattern file"
        )
        if path:
            self.exp_path_var.set(path)


    # ---------------- run handling / queue polling ----------------

    def _on_run(self):
        if self.worker_thread and self.worker_thread.is_alive():
            messagebox.showinfo(
                "Busy",
                "A matching run is already in progress.",
            )
            return

        # Manual valid paths can be used immediately, even if a previously
        # requested Downloads search is still finishing in the background.
        for key in self._reference_active:
            text = self.vars[key].get().strip()
            if key == "composition_file" and not text:
                continue
            try:
                ready = bool(text) and resolve_project_path(text).is_file()
            except (OSError, ValueError, RuntimeError):
                ready = False
            if not ready:
                messagebox.showinfo(
                    "Finding data", "Please wait for the reference-file search to finish "
                    "or enter a valid path manually."
                )
                return

        exp_path_text = self.exp_path_var.get().strip()
        if not exp_path_text:
            messagebox.showerror(
                "Missing file",
                "Please choose an experimental pattern file first.",
            )
            return

        exp_path = resolve_project_path(exp_path_text)

        try:
            cfg = self._collect_config()
            shifts = self._generate_perturbation_shifts(cfg)
        except (ValueError, OSError, RuntimeError) as exc:
            messagebox.showerror(
                "Invalid setting",
                f"Could not parse a settings field:\n{exc}",
            )
            return

        self._clear_log()
        self._clear_run_views()

        self.progress["value"] = 0
        self.progress["maximum"] = 1
        self.status_var.set(
            f"Preparing {len(shifts)} PXRD run(s)..."
        )
        self.run_button.state(["disabled"])

        self.worker_thread = threading.Thread(
            target=self._worker_entry,
            args=(cfg, exp_path, shifts),
            daemon=True,
        )
        self.worker_thread.start()

    def _worker_entry(
        self,
        cfg: MatchConfig,
        exp_path: Path,
        shifts: np.ndarray,
    ):
        def log(msg: str):
            self.msg_queue.put(("log", msg))

        try:
            total_runs = len(shifts)

            for run_number, shift in enumerate(shifts, start=1):
                shift = float(shift)

                log("")
                log("#" * 72)
                log(
                    f"PERTURBATION RUN {run_number}/{total_runs} | "
                    f"2theta shift = {shift:+.6f} deg"
                )
                log("#" * 72)

                def progress_cb(done, total, rn=run_number):
                    self.msg_queue.put(
                        (
                            "progress",
                            rn,
                            total_runs,
                            done,
                            total,
                        )
                    )

                result = run_matching_pipeline(
                    cfg if run_number == 1 else replace(cfg, rebuild_mmap_cache=False),
                    exp_path,
                    log,
                    progress_cb,
                    two_theta_shift=shift,
                )

                self.msg_queue.put(
                    (
                        "run_done",
                        result,
                        run_number,
                        total_runs,
                    )
                )

            self.msg_queue.put(("all_done", total_runs))

        except Exception:
            self.msg_queue.put(("error", traceback.format_exc()))

    # ---------------- queue polling / UI updates ----------------

    def _poll_queue(self):
        try:
            while True:
                item = self.msg_queue.get_nowait()
                tag = item[0]

                if tag == "log":
                    self._append_log(item[1])

                elif tag == "reference_search_done":
                    self._finish_reference_search(*item[1:])

                elif tag == "progress":
                    (
                        run_number,
                        total_runs,
                        done,
                        total,
                    ) = item[1:5]

                    # Show both the current run's range progress and
                    # which perturbation run is active.
                    self.progress["maximum"] = max(total, 1)
                    self.progress["value"] = done
                    self.status_var.set(
                        f"Run {run_number}/{total_runs}: "
                        f"scoring range {done}/{total}"
                    )

                elif tag == "run_done":
                    result, run_number, total_runs = item[1:4]
                    self._on_pipeline_done(
                        result,
                        run_number,
                        total_runs,
                    )

                elif tag == "all_done":
                    total_runs = item[1]
                    self.run_button.state(["!disabled"])
                    self.progress["value"] = self.progress["maximum"]
                    self.status_var.set(
                        f"Completed all {total_runs} PXRD run(s)."
                    )

                elif tag == "error":
                    self._on_pipeline_error(item[1])

        except queue.Empty:
            pass

        self.root.after(100, self._poll_queue)

    def _append_log(self, msg: str):
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, msg + "\n")

        line_count = int(
            self.log_text.index("end-1c").split(".")[0]
        )
        if line_count > 4000:
            self.log_text.delete("1.0", "1000.0")

        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _clear_log(self):
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _clear_run_views(self):
        for tab_id in self.run_notebook.tabs():
            widget = self.run_notebook.nametowidget(tab_id)
            self.run_notebook.forget(tab_id)
            widget.destroy()

        self.run_views.clear()
        self.result = None

        # The Composition Target Search bar (pxrd_frontend/views/results.py) is
        # pinned above the run notebook and is never torn down here,
        # but its result text needs to be reset -- otherwise a stale
        # "FOUND in run 3 of 5" from the previous batch of perturbation
        # runs would keep showing after a brand new run starts.
        self._reset_target_search()

        self.empty_results_frame = ttk.Frame(
            self.run_notebook,
            padding=20,
        )
        ttk.Label(
            self.empty_results_frame,
            text="Preparing perturbation runs...",
            justify=tk.CENTER,
        ).pack(expand=True)

        self.run_notebook.add(
            self.empty_results_frame,
            text="Preparing...",
        )

    def _on_pipeline_error(self, tb_text: str):
        self.run_button.state(["!disabled"])
        self.status_var.set("Error.")
        self._append_log("ERROR:\n" + tb_text)

        messagebox.showerror(
            "Matching failed",
            tb_text.splitlines()[-1]
            if tb_text
            else "Unknown error",
        )

    # ---------------- per-run result tabs ----------------
