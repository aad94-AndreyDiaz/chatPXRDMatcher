"""
pxrd_frontend/views/results.py
============================================================
ResultsMixin: builds the Results/Plot notebook, creates one tab per
perturbation run (match table + stacked comparison plot), and
handles plotting / axis toggling / double-click-to-plot. Mixed into
PXRDMatcherApp (pxrd_frontend/app/window.py).

Also builds two features that live OUTSIDE the per-run notebook, so
they persist across runs instead of being torn down/rebuilt every
time a new set of perturbation runs starts (see
_clear_run_views/_build_widgets in pxrd_frontend/app/window.py, which only ever
forget() the tabs inside self.run_notebook):

  * A "Composition Target Search" bar pinned to the top of the
    Results/Plot tab. You can type a composition at any time --
    including after every run has finished -- and it reports whether
    that composition shows up anywhere across all the (deduplicated)
    perturbation runs, using pxrd_backend/chemistry/elements.py for Hill-notation
    normalization so "cu2o", "Cu2O", and "CU2O1" all match the same
    entry. Deduplication is per-run-per-structure (a structure listed
    in both the Top Matches tree and the Compositional Guess tab for
    the same run is only counted once for that run), and the result
    text separately reports how many *runs* the composition appeared
    in vs. how many unique structures that represents.

  * A scrollable container (canvas + vertical scrollbar) wrapping the
    run notebook and the axis controls, so nothing on the tab is ever
    stuck off-screen -- mouse-wheel scrolling is active whenever the
    pointer is over that area.
============================================================
"""

from __future__ import annotations

from typing import Optional

import numpy as np

import tkinter as tk
from tkinter import ttk

import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from pxrd_backend.data.cache import get_pattern_for_structure, to_intensity_scale
from pxrd_backend.chemistry.elements import normalize_formula_to_hill
from pxrd_backend.matching.pipeline import PipelineResult


_TARGET_SEARCH_IDLE_TEXT = (
    "Enter a composition above and press Search (available any time, "
    "including after all runs have finished)."
)


class ResultsMixin:
    def _build_results_tab(self):
        # --------------------------------------------------------
        # Pinned above everything else, built once, never destroyed by
        # a new run -- this is what makes the search usable both
        # during and after a set of perturbation runs.
        # --------------------------------------------------------
        self._build_target_search_bar()

        # --------------------------------------------------------
        # Everything else (the per-run notebook + axis controls) lives
        # inside a scrollable canvas so long content can't get stuck
        # off the bottom of the window.
        # --------------------------------------------------------
        self._build_scrollable_container()
        container = self.results_scroll_inner

        # Every perturbation run gets its own tab. This prevents a later
        # run from replacing the tree/plot of an earlier run.
        self.run_notebook = ttk.Notebook(container)
        self.run_notebook.pack(fill=tk.BOTH, expand=True)

        self.empty_results_frame = ttk.Frame(self.run_notebook, padding=20)
        ttk.Label(
            self.empty_results_frame,
            text=(
                "No runs yet.\n\n"
                "Enable 2theta perturbation experiments in Settings "
                "to run multiple shifted versions of the experimental pattern."
            ),
            justify=tk.CENTER,
        ).pack(expand=True)

        self.run_notebook.add(
            self.empty_results_frame,
            text="No runs",
        )

        self.axis_control_frame = ttk.Frame(container)
        self.axis_control_frame.pack(
            side=tk.BOTTOM,
            fill=tk.X,
            pady=(6, 0),
        )

        ttk.Label(
            self.axis_control_frame,
            text="Y axis:",
        ).pack(side=tk.LEFT, padx=(4, 2))

        ttk.Radiobutton(
            self.axis_control_frame,
            text="sqrt(Intensity)",
            variable=self.y_axis_mode,
            value="sqrt",
            command=self._on_axis_toggle,
        ).pack(side=tk.LEFT, padx=2)

        ttk.Radiobutton(
            self.axis_control_frame,
            text="Intensity",
            variable=self.y_axis_mode,
            value="intensity",
            command=self._on_axis_toggle,
        ).pack(side=tk.LEFT, padx=(2, 16))

        ttk.Label(
            self.axis_control_frame,
            text="X axis:",
        ).pack(side=tk.LEFT, padx=(4, 2))

        ttk.Radiobutton(
            self.axis_control_frame,
            text="2theta (deg)",
            variable=self.x_axis_mode,
            value="2theta",
            command=self._on_axis_toggle,
        ).pack(side=tk.LEFT, padx=2)

        ttk.Radiobutton(
            self.axis_control_frame,
            text="d-spacing (A)",
            variable=self.x_axis_mode,
            value="d",
            command=self._on_axis_toggle,
        ).pack(side=tk.LEFT, padx=2)

    # ---------------- persistent composition target search ----------------

    def _build_target_search_bar(self):
        """
        A search bar pinned to the top of the Results/Plot tab, built
        once in _build_results_tab and never rebuilt/destroyed by
        _clear_run_views -- that's what keeps it visible and usable
        both mid-run and after every run has concluded.
        """
        frame = ttk.Labelframe(
            self.results_tab,
            text="Composition Target Search",
            padding=6,
        )
        frame.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))

        ttk.Label(
            frame,
            text="Composition:",
        ).pack(side=tk.LEFT, padx=(2, 4))

        self.target_search_var = tk.StringVar(value=self.runtime_defaults.desktop["target_search"])
        entry = ttk.Entry(
            frame,
            textvariable=self.target_search_var,
            width=24,
        )
        entry.pack(side=tk.LEFT, padx=(0, 6))
        entry.bind("<Return>", lambda event: self._on_target_search())

        ttk.Button(
            frame,
            text="Search",
            command=self._on_target_search,
        ).pack(side=tk.LEFT, padx=(0, 12))

        self.target_search_result_var = tk.StringVar(value=_TARGET_SEARCH_IDLE_TEXT)
        ttk.Label(
            frame,
            textvariable=self.target_search_result_var,
            justify=tk.LEFT,
            wraplength=1100,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        self.target_search_frame = frame

    def _collect_composition_index(self) -> dict:
        """
        Build {normalized_hill_composition: [match dict, ...]} across
        every run view currently held in self.run_views, using
        pxrd_backend.chemistry.elements.normalize_formula_to_hill so differently-cased
        or differently-ordered composition strings ("cu2o", "Cu2O1")
        collapse onto the same key.

        Deduplication is per-run-per-structure: the same structure
        showing up in both the Top Matches tree and the Compositional
        Guess tab for one run is only recorded once for that run.
        The same structure appearing across different shift runs is
        NOT collapsed here -- each run's occurrence is kept so the
        caller can report exactly which runs a composition showed up
        in, then de-duplicate by structure_index itself for a "unique
        structures" count.
        """
        index: dict[str, list[dict]] = {}

        for view in self.run_views:
            result = view["result"]
            run_number = view["run_number"]
            seen_this_run: set = set()

            def add(display_id, composition, structure_index, rank, score, source):
                if structure_index in seen_this_run:
                    return
                seen_this_run.add(structure_index)

                if not composition or composition == "N/A":
                    return

                normalized = normalize_formula_to_hill(composition)
                if not normalized:
                    return

                index.setdefault(normalized, []).append(
                    {
                        "run_number": run_number,
                        "display_id": display_id,
                        "structure_index": structure_index,
                        "rank": rank,
                        "score": score,
                        "source": source,
                    }
                )

            for (
                rank,
                display_id,
                full_name,
                score,
                composition,
                structure_index,
            ) in result.top_rows:
                add(display_id, composition, structure_index, rank, score, "Top Matches")

            for (
                display_id,
                full_name,
                composition,
                structure_index,
            ) in result.compositional_guess_bucket:
                add(display_id, composition, structure_index, None, None, "Compositional Guess")

        return index

    def _on_target_search(self):
        raw = self.target_search_var.get().strip()

        if not raw:
            self.target_search_result_var.set(
                "Type a composition to search for, e.g. 'Cu2O' or 'Fe2O3'."
            )
            return

        normalized_target = normalize_formula_to_hill(raw)
        if not normalized_target:
            self.target_search_result_var.set(
                f"Could not parse '{raw}' as a composition -- check the spelling/format."
            )
            return

        if not self.run_views:
            self.target_search_result_var.set(
                f"'{normalized_target}': no runs available yet -- run matching first."
            )
            return

        composition_index = self._collect_composition_index()
        matches = composition_index.get(normalized_target)

        total_runs = self.run_views[0]["total_runs"]
        unique_structures_seen = sum(len(v) for v in composition_index.values())

        if not matches:
            self.target_search_result_var.set(
                f"'{normalized_target}' was NOT found among the deduplicated "
                f"structures seen across {len(self.run_views)}/{total_runs} "
                f"run(s) so far ({unique_structures_seen:,} structure "
                f"occurrence(s) scanned)."
            )
            return

        unique_structure_ids = {m["structure_index"] for m in matches}
        run_numbers = sorted({m["run_number"] for m in matches})

        detail_bits = []
        for m in matches:
            rank_text = (
                f"rank {m['rank']:,}"
                if m["rank"] is not None
                else "unscored guess"
            )
            detail_bits.append(
                f"run {m['run_number']} [{m['source']}: {m['display_id']}, {rank_text}]"
            )

        self.target_search_result_var.set(
            f"'{normalized_target}' FOUND -- {len(unique_structure_ids)} unique "
            f"structure(s), present in run(s) "
            f"{', '.join(str(r) for r in run_numbers)} of "
            f"{len(self.run_views)}/{total_runs}: " + "; ".join(detail_bits)
        )

    def _reset_target_search(self):
        """Called by pxrd_frontend/app/window.py's _clear_run_views when a new set of
        perturbation runs starts, so stale results from a previous run
        set aren't left on screen."""
        if hasattr(self, "target_search_result_var"):
            self.target_search_result_var.set(_TARGET_SEARCH_IDLE_TEXT)

    # ---------------- scrollable container ----------------

    def _build_scrollable_container(self):
        """
        Wrap everything below the search bar (the per-run notebook and
        the axis controls) in a canvas + vertical scrollbar so content
        that doesn't fit the window is reachable by scrolling instead
        of being cut off. Mouse-wheel scrolling is bound/unbound as
        the pointer enters/leaves the canvas so it doesn't fight with
        scrolling elsewhere in the app (e.g. the Log tab).
        """
        outer = ttk.Frame(self.results_tab)
        outer.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        canvas = tk.Canvas(outer, highlightthickness=0)
        vscroll = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vscroll.set)

        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vscroll.pack(side=tk.RIGHT, fill=tk.Y)

        inner = ttk.Frame(canvas)
        inner_window = canvas.create_window((0, 0), window=inner, anchor="nw")

        def _on_inner_configure(event):
            canvas.configure(scrollregion=canvas.bbox("all"))

        inner.bind("<Configure>", _on_inner_configure)

        def _on_canvas_configure(event):
            # Keep the inner frame's width matched to the canvas so
            # horizontal space is used normally; only vertical space
            # scrolls.
            canvas.itemconfig(inner_window, width=event.width)

        canvas.bind("<Configure>", _on_canvas_configure)

        def _on_mousewheel(event):
            if event.num == 4:
                canvas.yview_scroll(-1, "units")
            elif event.num == 5:
                canvas.yview_scroll(1, "units")
            else:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        def _bind_mousewheel(_event):
            canvas.bind_all("<MouseWheel>", _on_mousewheel)
            canvas.bind_all("<Button-4>", _on_mousewheel)
            canvas.bind_all("<Button-5>", _on_mousewheel)

        def _unbind_mousewheel(_event):
            canvas.unbind_all("<MouseWheel>")
            canvas.unbind_all("<Button-4>")
            canvas.unbind_all("<Button-5>")

        canvas.bind("<Enter>", _bind_mousewheel)
        canvas.bind("<Leave>", _unbind_mousewheel)

        self.results_scroll_canvas = canvas
        self.results_scroll_inner = inner

    # ---------------- browse helpers ----------------

    def _create_run_view(
        self,
        result: PipelineResult,
        run_number: int,
        total_runs: int,
    ) -> dict:
        # Remove placeholder on the first completed run.
        if self.empty_results_frame is not None:
            tabs = self.run_notebook.tabs()
            if tabs:
                try:
                    self.run_notebook.forget(tabs[0])
                except tk.TclError:
                    pass
            self.empty_results_frame = None

        frame = ttk.Frame(self.run_notebook, padding=6)

        paned = ttk.Panedwindow(
            frame,
            orient=tk.VERTICAL,
        )
        paned.pack(fill=tk.BOTH, expand=True)

        top_frame = ttk.Frame(paned)
        bottom_frame = ttk.Frame(paned)

        paned.add(top_frame, weight=1)
        paned.add(bottom_frame, weight=2)

        # --------------------------------------------------------
        # NEW: an inner notebook inside top_frame lets a run show both
        # the existing "Top Matches" tree AND, when the Compositional
        # Guess feature produced a nonempty bucket, a second tab that
        # lists every structure sharing that reduced composition, for
        # side-by-side eyeballing against the experimental pattern.
        # Both trees drive the same plot canvas below via
        # _plot_match_for_view, so nothing about the plotting pipeline
        # changes -- only which structure_index gets passed in.
        # --------------------------------------------------------
        top_notebook = ttk.Notebook(top_frame)
        top_notebook.pack(fill=tk.BOTH, expand=True)

        matches_frame = ttk.Frame(top_notebook)
        top_notebook.add(matches_frame, text="Top Matches")

        columns = (
            "rank",
            "id",
            "score",
            "composition",
        )

        tree = ttk.Treeview(
            matches_frame,
            columns=columns,
            show="headings",
            height=10,
        )

        for col, label, width in (
            ("rank", "Rank", 60),
            ("id", "Structure ID", 320),
            ("score", "Score", 100),
            ("composition", "Composition", 220),
        ):
            tree.heading(col, text=label)
            tree.column(
                col,
                width=width,
                anchor="w",
            )

        vsb = ttk.Scrollbar(
            matches_frame,
            orient="vertical",
            command=tree.yview,
        )
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(
            side=tk.LEFT,
            fill=tk.BOTH,
            expand=True,
        )
        vsb.pack(
            side=tk.RIGHT,
            fill=tk.Y,
        )

        button_row = ttk.Frame(bottom_frame)
        button_row.pack(
            side=tk.TOP,
            fill=tk.X,
        )

        shift_text = f"{result.two_theta_shift:+.6f} deg"

        ttk.Label(
            button_row,
            text=(
                f"Run {run_number}/{total_runs} | "
                f"Experimental 2theta shift: {shift_text} | "
                "Double-click a row to plot that match."
            ),
        ).pack(
            side=tk.LEFT,
            padx=4,
            pady=4,
        )

        # ----------------------------------------------------------------
        # Surface the element-exclusion filter and target-composition
        # report that were actually applied to THIS run, directly on the
        # Results tab -- previously these were only ever written to the
        # Log tab (see pxrd_backend.matching.pipeline.run_matching_pipeline's log() calls),
        # so there was no way to see, from the Results tab itself, which
        # excluded-elements list (or target composition) produced a given
        # run's matches. `result.excluded_elements` and
        # `result.target_report` are already computed and attached to
        # PipelineResult in pxrd_backend/matching/pipeline.py -- nothing on the backend
        # needs to change, this just reads them.
        # ----------------------------------------------------------------
        info_row = ttk.Frame(bottom_frame)
        info_row.pack(
            side=tk.TOP,
            fill=tk.X,
        )

        excluded_text = (
            ", ".join(result.excluded_elements)
            if result.excluded_elements
            else "none"
        )
        ttk.Label(
            info_row,
            text=(
                f"Excluded elements: {excluded_text}   |   "
                f"Structures scored: {result.number_of_structures_scored:,} "
                f"of {result.number_of_structures:,}"
            ),
        ).pack(
            side=tk.LEFT,
            padx=4,
            pady=(0, 4),
        )

        if result.target_report:
            best_entry = min(
                result.target_report,
                key=lambda entry: entry["rank"],
            )
            target_text = (
                f"Target '{result.cfg.target_composition}': "
                f"{best_entry['display_id']} | "
                f"rank {best_entry['rank']:,} of {best_entry['of']:,} "
                f"(top {best_entry['percentile']:.4f}%)"
            )
        elif result.cfg.target_composition_known:
            target_text = (
                f"Target '{result.cfg.target_composition}': "
                "no cached structures found with this composition."
            )
        else:
            target_text = "Target composition search: off."

        ttk.Label(
            info_row,
            text=target_text,
        ).pack(
            side=tk.LEFT,
            padx=(16, 4),
            pady=(0, 4),
        )

        view = {
            "result": result,
            "run_number": run_number,
            "total_runs": total_runs,
            "frame": frame,
            "tree": tree,
            "tree_index_map": {},
            "tree_name_map": {},
            "bucket_index_map": {},
            "bucket_name_map": {},
            "bucket_comp_map": {},
            "figure": plt.Figure(
                figsize=(9, 5.5),
                dpi=100,
            ),
            "last_plot_args": None,
            "current_plot_title": "",
        }

        # --------------------------------------------------------
        # Compositional Guess tab: only shown when the feature was on
        # and actually found matching structures. Reuses the exact
        # same plot canvas/axes as the Top Matches tree below --
        # double-clicking a bucket row just calls _plot_match_for_view
        # with score=None to indicate "not scored, purely a guess".
        # --------------------------------------------------------
        if result.compositional_guess_bucket:
            guess_frame = ttk.Frame(top_notebook)
            top_notebook.add(
                guess_frame,
                text=f"Compositional Guess ({len(result.compositional_guess_bucket)})",
            )
            self._populate_bucket_tab(guess_frame, view, result)

        ttk.Button(
            button_row,
            text="Save Match List",
            command=lambda v=view: self._on_save_matchlist_for_view(v),
        ).pack(
            side=tk.RIGHT,
            padx=4,
            pady=4,
        )

        ttk.Button(
            button_row,
            text="Save Figure",
            command=lambda v=view: self._on_save_figure_for_view(v),
        ).pack(
            side=tk.RIGHT,
            padx=4,
            pady=4,
        )

        figure = view["figure"]
        view["ax_sim"] = figure.add_subplot(211)
        view["ax_exp"] = figure.add_subplot(
            212,
            sharex=view["ax_sim"],
        )

        canvas = FigureCanvasTkAgg(
            figure,
            master=bottom_frame,
        )
        view["canvas"] = canvas

        canvas.get_tk_widget().pack(
            fill=tk.BOTH,
            expand=True,
        )

        tree.bind(
            "<Double-1>",
            lambda event, v=view: self._on_tree_double_click_for_view(
                event,
                v,
            ),
        )

        tab_text = (
            f"Run {run_number}: "
            f"{result.two_theta_shift:+.3f} deg"
        )

        self.run_notebook.add(
            frame,
            text=tab_text,
        )

        tab_id = str(frame)
        view["tab_id"] = tab_id
        self.run_views.append(view)

        self._reset_plot_for_view(view)

        return view

    def _populate_bucket_tab(self, parent, view: dict, result: PipelineResult):
        """
        Build the tree for the Compositional Guess tab: one row per
        structure in result.compositional_guess_bucket. No score
        column, since bucket members are never scored against the
        experimental pattern -- this is a first-glance visual
        comparison only.
        """
        tree = ttk.Treeview(
            parent,
            columns=("id", "composition"),
            show="headings",
            height=10,
        )

        for col, label, width in (
            ("id", "Structure ID", 360),
            ("composition", "Composition", 220),
        ):
            tree.heading(col, text=label)
            tree.column(col, width=width, anchor="w")

        vsb = ttk.Scrollbar(
            parent,
            orient="vertical",
            command=tree.yview,
        )
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        for display_id, full_name, composition, structure_index in result.compositional_guess_bucket:
            iid = tree.insert(
                "",
                "end",
                values=(display_id, composition),
            )
            view["bucket_index_map"][iid] = structure_index
            view["bucket_name_map"][iid] = display_id
            view["bucket_comp_map"][iid] = composition

        tree.bind(
            "<Double-1>",
            lambda event, v=view, t=tree: self._on_bucket_tree_double_click_for_view(
                event, v, t
            ),
        )

        view["bucket_tree"] = tree

    def _on_bucket_tree_double_click_for_view(self, event, view: dict, tree):
        item = tree.identify_row(event.y)
        if not item:
            return

        structure_index = view["bucket_index_map"].get(item)
        if structure_index is None:
            return

        display_id = view["bucket_name_map"][item]
        composition = view["bucket_comp_map"][item]

        # score=None signals "this is a compositional guess, not a
        # scored match" -- _plot_match_for_view labels the plot title
        # accordingly instead of showing a fabricated score.
        self._plot_match_for_view(
            view,
            view["result"],
            structure_index,
            display_id,
            None,
            composition,
        )

    def _on_pipeline_done(
        self,
        result: PipelineResult,
        run_number: int,
        total_runs: int,
    ):
        self.result = result

        view = self._create_run_view(
            result,
            run_number,
            total_runs,
        )

        tree = view["tree"]

        for (
            rank,
            display_id,
            full_name,
            score,
            composition,
            structure_index,
        ) in result.top_rows:
            iid = tree.insert(
                "",
                "end",
                values=(
                    rank,
                    display_id,
                    f"{score:.6f}",
                    composition,
                ),
            )

            view["tree_index_map"][iid] = structure_index
            view["tree_name_map"][iid] = display_id

        if result.target_report:
            for entry in result.target_report:
                self._append_log(
                    f"TARGET shift {result.two_theta_shift:+.6f} | "
                    f"{entry['display_id']} | "
                    f"score {entry['score']:.6f} | "
                    f"exact global rank {entry['rank']:,} "
                    f"of {entry['of']:,} "
                    f"(top {entry['percentile']:.4f}%)"
                )

        if result.compositional_guess_bucket:
            self._append_log(
                f"COMPOSITIONAL GUESS shift {result.two_theta_shift:+.6f} | "
                f"'{result.cfg.compositional_guess_composition}' | "
                f"{len(result.compositional_guess_bucket):,} structure(s) found."
            )
        elif result.cfg.compositional_guess_enabled:
            self._append_log(
                f"COMPOSITIONAL GUESS shift {result.two_theta_shift:+.6f} | "
                f"'{result.cfg.compositional_guess_composition}' | "
                "no cached structures found with this composition."
            )

        if result.top_rows:
            (
                best_rank,
                best_id,
                best_full_name,
                best_score,
                best_comp,
                best_idx,
            ) = result.top_rows[0]

            self._plot_match_for_view(
                view,
                result,
                best_idx,
                best_id,
                best_score,
                best_comp,
            )

            self._auto_save_figure_for_view(view)
            self._auto_save_matchlist_for_view(view)

        else:
            self._append_log(
                f"No matches for shift "
                f"{result.two_theta_shift:+.6f} deg."
            )

        # Select the newest run tab so the user sees its results.
        try:
            self.run_notebook.select(view["frame"])
        except tk.TclError:
            pass

    # ---------------- plotting ----------------

    def _reset_plot_for_view(self, view: dict):
        ax_sim = view["ax_sim"]
        ax_exp = view["ax_exp"]

        ax_sim.clear()
        ax_exp.clear()

        ax_sim.set_ylabel("Intensity")
        ax_sim.set_title("(no match plotted yet)")

        ax_exp.set_ylabel("Intensity")
        ax_exp.set_xlabel(r"2theta (deg)")
        ax_exp.set_title("Experimental pattern")

        ax_sim.set_ylim(0, 105)
        ax_exp.set_ylim(0, 105)

        view["canvas"].draw_idle()

    def _get_selected_view(self) -> Optional[dict]:
        if not self.run_views:
            return None

        selected = self.run_notebook.select()
        if not selected:
            return self.run_views[-1]

        for view in self.run_views:
            if str(view["frame"]) == str(selected):
                return view

        return self.run_views[-1]

    def _on_axis_toggle(self):
        view = self._get_selected_view()
        if view is None:
            return

        if view["last_plot_args"] is not None:
            self._plot_match_for_view(
                view,
                *view["last_plot_args"],
            )

    def _plot_match_for_view(
        self,
        view: dict,
        result: PipelineResult,
        structure_index: int,
        display_id: str,
        score: Optional[float],
        composition: str,
    ):
        # score is Optional[float]: a real match carries its numeric
        # score; a Compositional Guess bucket entry passes None since
        # it was never scored against the experimental pattern.
        view["last_plot_args"] = (
            result,
            structure_index,
            display_id,
            score,
            composition,
        )

        (
            x2_sim,
            d_sim,
            y_sim_sqrt,
        ) = get_pattern_for_structure(
            structure_index,
            result.offsets,
            result.flat_d,
            result.flat_i,
            result.wavelength,
        )

        x2_exp = result.exp_theta.astype(np.float64)
        d_exp = result.exp_d.astype(np.float64)
        y_exp_sqrt = result.exp_display.astype(np.float64)

        y_mode = self.y_axis_mode.get()

        if y_mode == "intensity":
            y_sim = to_intensity_scale(y_sim_sqrt)
            y_exp = to_intensity_scale(y_exp_sqrt)
            y_label = "Intensity"
        else:
            y_sim = y_sim_sqrt
            y_exp = y_exp_sqrt
            y_label = r"$\sqrt{\mathrm{Intensity}}$"

        x_mode = self.x_axis_mode.get()

        if x_mode == "d":
            x_sim = d_sim
            x_exp = d_exp
            x_label = r"d-spacing ($\mathrm{\AA}$)"
        else:
            x_sim = x2_sim
            x_exp = x2_exp
            x_label = r"2theta (deg)"

        ax_sim = view["ax_sim"]
        ax_exp = view["ax_exp"]

        ax_sim.clear()
        ax_exp.clear()

        ax_sim.vlines(
            x_sim,
            0,
            y_sim,
        )
        ax_sim.set_ylim(0, 105)
        ax_sim.set_ylabel(y_label)

        score_text = (
            f"score {score:.4f}"
            if score is not None
            else "compositional guess (not scored)"
        )
        ax_sim.set_title(
            f"{display_id}  | "
            f"{score_text}  | "
            f"{composition}  | "
            f"shift {result.two_theta_shift:+.4f} deg"
        )

        ax_exp.vlines(
            x_exp,
            0,
            y_exp,
        )
        ax_exp.set_ylim(0, 105)
        ax_exp.set_ylabel(y_label)
        ax_exp.set_xlabel(x_label)
        ax_exp.set_title(
            f"Experimental pattern "
            f"(2theta shift {result.two_theta_shift:+.4f} deg)"
        )

        if x_sim.size and x_exp.size:
            xmin = min(
                float(x_sim.min()),
                float(x_exp.min()),
            )
            xmax = max(
                float(x_sim.max()),
                float(x_exp.max()),
            )
            pad = (
                (xmax - xmin) * 0.02
                if xmax > xmin
                else 1.0
            )
            ax_sim.set_xlim(
                xmin - pad,
                xmax + pad,
            )

        view["figure"].tight_layout()
        view["canvas"].draw_idle()
        view["current_plot_title"] = display_id

    def _on_tree_double_click_for_view(
        self,
        event,
        view: dict,
    ):
        item = view["tree"].identify_row(event.y)

        if not item:
            return

        structure_index = view["tree_index_map"].get(item)
        if structure_index is None:
            return

        values = view["tree"].item(
            item,
            "values",
        )

        (
            rank,
            display_id,
            score_text,
            composition,
        ) = values

        self._plot_match_for_view(
            view,
            view["result"],
            structure_index,
            display_id,
            float(score_text),
            composition,
        )
