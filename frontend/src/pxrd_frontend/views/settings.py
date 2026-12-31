"""
pxrd_frontend/views/settings.py
============================================================
SettingsMixin: builds the Settings tab, collects/validates the
MatchConfig from the widgets, and generates the 2theta perturbation
shift list. Mixed into PXRDMatcherApp (pxrd_frontend/app/window.py).
============================================================
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

import numpy as np

from pxrd_backend.chemistry.composition import reduced_hill_key
from pxrd_backend.config.settings import MatchConfig, perturbation_shifts, validate_config
from pxrd_frontend.components.tooltip import Tooltip
from pxrd_backend.chemistry.elements import (
    format_excluded_elements,
    normalize_formula_to_hill,
    parse_excluded_elements,
)


class SettingsMixin:
    def _build_settings_tab(self):
        # --------------------------------------------------------
        # Scrollable container
        # --------------------------------------------------------
        # The Settings tab has ~20+ grid rows across several LabelFrame
        # sections (exclusion filter, perturbation, target composition,
        # subclass guards, output paths). This wraps all the content in a
        # Canvas + vertical Scrollbar so every field stays reachable no
        # matter the window size.
        container = self.settings_tab

        canvas = tk.Canvas(container, borderwidth=0, highlightthickness=0)
        vscroll = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vscroll.set)

        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vscroll.pack(side=tk.RIGHT, fill=tk.Y)

        # `f` is the actual frame every widget below gets gridded into.
        f = ttk.Frame(canvas, padding=8)
        window_id = canvas.create_window((0, 0), window=f, anchor="nw")

        def _on_frame_configure(event=None):
            # Recompute the scrollable region whenever the inner frame's
            # size changes (e.g. as widgets are added below).
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _on_canvas_configure(event):
            # Keep the inner frame's width matched to the canvas's width
            # so grid columns still stretch/wrap the way they did before.
            canvas.itemconfig(window_id, width=event.width)

        f.bind("<Configure>", _on_frame_configure)
        canvas.bind("<Configure>", _on_canvas_configure)

        def _on_mousewheel(event):
            # Windows/macOS report a signed `delta`; scale it down to a
            # small number of "units" so one wheel notch feels natural.
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        def _on_mousewheel_linux_up(event):
            canvas.yview_scroll(-1, "units")

        def _on_mousewheel_linux_down(event):
            canvas.yview_scroll(1, "units")

        def _bind_mousewheel(event=None):
            # Only capture wheel events while the pointer is actually over
            # the Settings tab, so scrolling elsewhere (e.g. the Log tab,
            # which has its own scrollbar) isn't affected.
            canvas.bind_all("<MouseWheel>", _on_mousewheel)
            canvas.bind_all("<Button-4>", _on_mousewheel_linux_up)
            canvas.bind_all("<Button-5>", _on_mousewheel_linux_down)

        def _unbind_mousewheel(event=None):
            canvas.unbind_all("<MouseWheel>")
            canvas.unbind_all("<Button-4>")
            canvas.unbind_all("<Button-5>")

        canvas.bind("<Enter>", _bind_mousewheel)
        canvas.bind("<Leave>", _unbind_mousewheel)

        self.vars: dict[str, tk.Variable] = {}
        self._prepare_reference_search()
        self._reference_tooltips = []

        def row(
            label,
            key,
            default,
            r,
            c=0,
            browse=False,
            save=False,
            discover=False,
        ):
            ttk.Label(
                f,
                text=label,
            ).grid(
                row=r,
                column=c * 3,
                sticky="w",
                pady=3,
                padx=(0, 6),
            )

            var = tk.StringVar(value=str(default) if default is not None else "")
            self.vars[key] = var

            entry = ttk.Entry(f, textvariable=var, width=48)
            entry.grid(
                row=r,
                column=c * 3 + 1,
                sticky="we",
                pady=3,
                padx=(0, 6),
            )

            if browse:
                cmd = (
                    self._make_browse_save(var) if save else self._make_browse_open(var)
                )
                controls = ttk.Frame(f)
                controls.grid(row=r, column=c * 3 + 2, sticky="w", pady=3)
                ttk.Button(controls, text="...", width=3, command=cmd).pack(side=tk.LEFT)

                if discover:
                    arrow = ttk.Button(
                        controls, text="▶", width=3,
                        command=lambda field=key: self._start_reference_search((field,)),
                    )
                    arrow.pack(side=tk.LEFT, padx=(4, 0))
                    self._reference_buttons[key] = arrow
                    self._reference_tooltips.append(Tooltip(arrow, "Find Path in Your Computer"))

                    status = tk.StringVar(value="")
                    self._reference_statuses[key] = status
                    ttk.Label(f, textvariable=status, wraplength=420).grid(
                        row=r, column=3, columnspan=3, sticky="w", padx=(6, 0)
                    )
                    var.trace_add("write", lambda *_args, field=key: self._reference_field_edited(field))

            return var

        row(
            "Composition-enabled cache (.npz):",
            "cache_file",
            self.cfg.cache_file,
            0,
            browse=True,
            discover=True,
        )
        row(
            "Mmap dir (blank = auto):",
            "mmap_dir",
            self.cfg.mmap_dir,
            1,
        )

        row(
            "Wavelength (A):",
            "wavelength",
            self.cfg.wavelength,
            2,
        )
        row(
            "2theta tolerance (deg):",
            "two_theta_tolerance",
            self.cfg.two_theta_tolerance,
            3,
        )
        row(
            "Subclass strata count:",
            "subclass_count",
            self.cfg.subclass_count,
            4,
        )
        row(
            "Top N to report:",
            "top_n",
            self.cfg.top_n,
            5,
        )

        row(
            "Intensity match threshold:",
            "intensity_match_threshold",
            self.cfg.intensity_match_threshold,
            2,
            c=1,
        )
        row(
            "Intensity quality (near):",
            "intensity_quality_near",
            self.cfg.intensity_quality_near,
            3,
            c=1,
        )
        row(
            "Intensity quality (floor):",
            "intensity_quality_floor",
            self.cfg.intensity_quality_floor,
            4,
            c=1,
        )
        row(
            "Intensity quality decay:",
            "intensity_quality_decay",
            self.cfg.intensity_quality_decay,
            5,
            c=1,
        )
        row(
            "Missing-peak penalty:",
            "missing_peak_penalty",
            self.cfg.missing_peak_penalty,
            6,
            c=1,
        )

        row(
            "Worker processes:",
            "nproc",
            self.cfg.nproc,
            7,
        )
        row(
            "Ranges per process:",
            "ranges_per_process",
            self.cfg.ranges_per_process,
            8,
        )

        self.rebuild_cache_var = tk.BooleanVar(value=self.cfg.rebuild_mmap_cache)
        ttk.Checkbutton(
            f,
            text="Force rebuild of memory-mapped cache",
            variable=self.rebuild_cache_var,
        ).grid(
            row=9,
            column=0,
            columnspan=2,
            sticky="w",
            pady=(6, 3),
        )

        # --------------------------------------------------------
        # Element exclusion filter
        # --------------------------------------------------------
        ttk.Separator(
            f,
            orient="horizontal",
        ).grid(
            row=10,
            column=0,
            columnspan=6,
            sticky="we",
            pady=10,
        )

        exclude_frame = ttk.LabelFrame(
            f,
            text="Exclude Elements from Cache Search",
            padding=8,
        )
        exclude_frame.grid(
            row=11,
            column=0,
            columnspan=6,
            sticky="we",
            pady=(0, 8),
        )

        ttk.Label(
            exclude_frame,
            text="Elements to omit (comma/space separated):",
        ).grid(
            row=0,
            column=0,
            sticky="w",
            padx=(0, 6),
            pady=3,
        )

        self.excluded_elements_var = tk.StringVar(value=self.cfg.excluded_elements)
        excluded_elements_entry = ttk.Entry(
            exclude_frame,
            textvariable=self.excluded_elements_var,
            width=40,
        )
        excluded_elements_entry.grid(
            row=0,
            column=1,
            sticky="we",
            pady=3,
        )

        def _normalize_excluded_elements_field(event=None):
            symbols = parse_excluded_elements(self.excluded_elements_var.get())
            self.excluded_elements_var.set(format_excluded_elements(symbols))

        # Reformat once the user leaves the field (not on every
        # keystroke, so mid-typing text isn't rewritten under them).
        excluded_elements_entry.bind("<FocusOut>", _normalize_excluded_elements_field)

        ttk.Label(
            exclude_frame,
            text=(
                "Any cached structure whose composition contains one of "
                "these elements is skipped in the bulk search (does not "
                "affect the known target composition below). Case-"
                "insensitive; a trailing count like 'Cu1' is treated the "
                "same as 'Cu'. Default is a short textbook starting point "
                "-- edit freely, e.g. for common substrate/mounting "
                "interferents."
            ),
            wraplength=1000,
            justify=tk.LEFT,
        ).grid(
            row=1,
            column=0,
            columnspan=2,
            sticky="w",
            pady=(5, 0),
        )

        exclude_frame.columnconfigure(1, weight=1)

        # --------------------------------------------------------
        # Experimental pattern perturbation section
        # --------------------------------------------------------
        ttk.Separator(
            f,
            orient="horizontal",
        ).grid(
            row=13,
            column=0,
            columnspan=6,
            sticky="we",
            pady=10,
        )

        perturb_frame = ttk.LabelFrame(
            f,
            text="Experimenting with Experimental Pattern",
            padding=8,
        )
        perturb_frame.grid(
            row=14,
            column=0,
            columnspan=6,
            sticky="we",
            pady=(0, 8),
        )

        self.perturb_enabled_var = tk.BooleanVar(value=self.cfg.perturbation_enabled)
        ttk.Checkbutton(
            perturb_frame,
            text="Enable 2theta perturbation experiments",
            variable=self.perturb_enabled_var,
        ).grid(
            row=0,
            column=0,
            columnspan=4,
            sticky="w",
            pady=(0, 5),
        )

        self.perturb_mode_var = tk.StringVar(value=self.cfg.perturbation_mode)
        ttk.Label(perturb_frame, text="Shift mode:").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Radiobutton(perturb_frame, text="Symmetric range (±)",
                        variable=self.perturb_mode_var, value="range").grid(row=1, column=1, sticky="w")
        ttk.Radiobutton(perturb_frame, text="Single signed shift",
                        variable=self.perturb_mode_var, value="single").grid(row=1, column=2, columnspan=2, sticky="w")

        range_fields = ttk.Frame(perturb_frame)
        range_fields.grid(row=2, column=0, columnspan=4, sticky="w", pady=3)
        self.perturb_range_var = tk.StringVar(value=str(self.cfg.perturbation_range))
        self.perturb_count_var = tk.StringVar(value=str(self.cfg.perturbation_count))
        ttk.Label(range_fields, text="Maximum 2theta shift (± degrees):").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Entry(range_fields, textvariable=self.perturb_range_var, width=12).pack(side=tk.LEFT, padx=(0, 20))
        ttk.Label(range_fields, text="Number of runs:").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Entry(range_fields, textvariable=self.perturb_count_var, width=8).pack(side=tk.LEFT)

        single_fields = ttk.Frame(perturb_frame)
        single_fields.grid(row=2, column=0, columnspan=4, sticky="w", pady=3)
        self.perturb_shift_var = tk.StringVar(value=str(self.cfg.perturbation_shift))
        ttk.Label(single_fields, text="Signed 2theta shift (degrees):").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Entry(single_fields, textvariable=self.perturb_shift_var, width=12).pack(side=tk.LEFT)

        help_var = tk.StringVar()
        ttk.Label(perturb_frame, textvariable=help_var, wraplength=1000, justify=tk.LEFT).grid(
            row=3, column=0, columnspan=4, sticky="w", pady=(5, 0),
        )

        def update_perturbation_fields(*_):
            if self.perturb_mode_var.get() == "single":
                range_fields.grid_remove()
                single_fields.grid()
                help_var.set("Positive shifts right; negative shifts left. Exactly one matching run.")
            else:
                single_fields.grid_remove()
                range_fields.grid()
                help_var.set("Example: ±0.30° with 7 runs produces -0.30°, -0.20°, -0.10°, "
                             "0°, +0.10°, +0.20°, +0.30°. Each shift is a separate matching run.")

        self.perturb_mode_var.trace_add("write", update_perturbation_fields)
        update_perturbation_fields()

        # --------------------------------------------------------
        # Target composition
        # --------------------------------------------------------
        ttk.Separator(
            f,
            orient="horizontal",
        ).grid(
            row=15,
            column=0,
            columnspan=6,
            sticky="we",
            pady=8,
        )

        self.target_known_var = tk.BooleanVar(value=self.cfg.target_composition_known)
        ttk.Checkbutton(
            f,
            text=(
                "I know the material's identity -- call out " "this exact composition:"
            ),
            variable=self.target_known_var,
        ).grid(
            row=16,
            column=0,
            columnspan=3,
            sticky="w",
        )

        self.target_composition_var = tk.StringVar(value=self.cfg.target_composition)
        target_composition_entry = ttk.Entry(
            f,
            textvariable=self.target_composition_var,
            width=30,
        )
        target_composition_entry.grid(
            row=16,
            column=3,
            sticky="w",
        )

        def _normalize_target_composition_field(event=None):
            normalized = normalize_formula_to_hill(self.target_composition_var.get())
            if normalized:
                self.target_composition_var.set(normalized)

        # Reformat into Hill notation once the user leaves the field --
        # "Cu1" and "cu" both become "Cu", matching how compositions are
        # stored/compared internally (pxrd_composition/pxrd_elements).
        target_composition_entry.bind("<FocusOut>", _normalize_target_composition_field)

        # --------------------------------------------------------
        # Compositional Guess
        #
        # Separate from the exact "known target composition" feature
        # above: this bucket is built by REDUCING both the guess and
        # every cached structure's composition to lowest integer ratio
        # before comparing (pxrd_backend.chemistry.composition.reduced_hill_key), so a
        # guess of "FeO2" also surfaces cache entries stored as
        # "Fe2O4"/"Fe4O8"/etc. Purely a first-glance visual comparison
        # tool -- it does not affect scoring, the bulk search, or the
        # target-composition report.
        # --------------------------------------------------------
        ttk.Separator(
            f,
            orient="horizontal",
        ).grid(
            row=21,
            column=0,
            columnspan=6,
            sticky="we",
            pady=8,
        )

        self.guess_enabled_var = tk.BooleanVar(
            value=self.cfg.compositional_guess_enabled
        )
        ttk.Checkbutton(
            f,
            text=(
                "Compositional Guess -- compare experimental pattern "
                "against every cached structure with this composition "
                "(reduces duplicates like Cu2O2 == CuO):"
            ),
            variable=self.guess_enabled_var,
        ).grid(
            row=22,
            column=0,
            columnspan=3,
            sticky="w",
        )

        self.guess_composition_var = tk.StringVar(
            value=self.cfg.compositional_guess_composition
        )
        guess_composition_entry = ttk.Entry(
            f,
            textvariable=self.guess_composition_var,
            width=30,
        )
        guess_composition_entry.grid(
            row=22,
            column=3,
            sticky="w",
        )

        def _normalize_guess_composition_field(event=None):
            normalized = reduced_hill_key(self.guess_composition_var.get())
            if normalized:
                self.guess_composition_var.set(normalized)

        # Reformat into reduced Hill notation once the user leaves the
        # field, same pattern as the target-composition field above --
        # "Cu2O2" becomes "CuO" so what's displayed matches the bucket
        # key that will actually be searched for.
        guess_composition_entry.bind("<FocusOut>", _normalize_guess_composition_field)

        # --------------------------------------------------------
        # Subclass guards (dense-pattern protection)
        # --------------------------------------------------------
        guard_frame = ttk.LabelFrame(
            f,
            text="Subclass Guards (dense-pattern protection)",
            padding=8,
        )
        guard_frame.grid(
            row=23,
            column=0,
            columnspan=6,
            sticky="we",
            pady=(8, 0),
        )

        for r, (label, key, default) in enumerate(
            [
                (
                    "Strict subclass weight cap (0-1]:",
                    "subclass_max_share",
                    self.cfg.subclass_max_share,
                ),
                (
                    "Unexplained-peak penalty:",
                    "extra_peak_penalty",
                    self.cfg.extra_peak_penalty,
                ),
                (
                    "Sim intensity cutoff ceiling (0-1, sqrt scale):",
                    "extra_peak_min_intensity",
                    self.cfg.extra_peak_min_intensity,
                ),
                (
                    "Shared sim-peak credit (0 = unique):",
                    "shared_peak_credit",
                    self.cfg.shared_peak_credit,
                ),
            ]
        ):
            ttk.Label(guard_frame, text=label).grid(
                row=r, column=0, sticky="w", pady=3, padx=(0, 6)
            )
            var = tk.StringVar(value=str(default))
            self.vars[key] = var
            ttk.Entry(guard_frame, textvariable=var, width=12).grid(
                row=r, column=1, sticky="w", pady=3
            )

        ttk.Label(
            f,
            text=(
                "Output figure path (blank = alongside experimental file; "
                "perturbation runs automatically receive unique shift suffixes):"
            ),
        ).grid(
            row=17,
            column=0,
            columnspan=4,
            sticky="w",
            pady=(10, 3),
        )

        self.output_fig_var = tk.StringVar(value=self.runtime_defaults.desktop["output_figure"])
        ttk.Entry(
            f,
            textvariable=self.output_fig_var,
            width=48,
        ).grid(
            row=18,
            column=0,
            columnspan=2,
            sticky="we",
        )
        ttk.Button(
            f,
            text="...",
            width=3,
            command=self._make_browse_save(
                self.output_fig_var,
                png=True,
            ),
        ).grid(row=18, column=2)

        ttk.Label(
            f,
            text=(
                "Output match-list CSV path (blank = alongside experimental file; "
                "perturbation runs automatically receive unique shift suffixes):"
            ),
        ).grid(
            row=19,
            column=0,
            columnspan=4,
            sticky="w",
            pady=(10, 3),
        )

        self.output_matchlist_var = tk.StringVar(value=self.runtime_defaults.desktop["output_matchlist"])
        ttk.Entry(
            f,
            textvariable=self.output_matchlist_var,
            width=48,
        ).grid(
            row=20,
            column=0,
            columnspan=2,
            sticky="we",
        )
        ttk.Button(
            f,
            text="...",
            width=3,
            command=self._make_browse_save(
                self.output_matchlist_var,
                csv=True,
            ),
        ).grid(row=20, column=2)

        for col in range(6):
            f.columnconfigure(col, weight=1)

    def _make_browse_open(self, var: tk.StringVar):
        def handler():
            path = filedialog.askopenfilename(title="Select file")
            if path:
                var.set(path)

        return handler

    def _make_browse_save(
        self,
        var: tk.StringVar,
        png: bool = False,
        csv: bool = False,
    ):
        def handler():
            kwargs = {"title": "Select output path"}

            if png:
                kwargs["defaultextension"] = ".png"
                kwargs["filetypes"] = [("PNG image", "*.png")]
            elif csv:
                kwargs["defaultextension"] = ".csv"
                kwargs["filetypes"] = [("CSV file", "*.csv")]

            path = filedialog.asksaveasfilename(**kwargs)
            if path:
                var.set(path)

        return handler

    # ---------------- config collection ----------------

    def _collect_config(self) -> MatchConfig:
        v = self.vars

        excluded_elements = parse_excluded_elements(self.excluded_elements_var.get())
        # Keep the field itself in sync with what was actually parsed,
        # same as the FocusOut handler -- covers the case where Run is
        # clicked without the field ever losing focus.
        self.excluded_elements_var.set(format_excluded_elements(excluded_elements))

        target_composition_raw = self.target_composition_var.get().strip()
        target_composition_normalized = normalize_formula_to_hill(
            target_composition_raw
        )
        target_composition = target_composition_normalized or target_composition_raw
        self.target_composition_var.set(target_composition)

        guess_composition_raw = self.guess_composition_var.get().strip()
        guess_composition_normalized = reduced_hill_key(guess_composition_raw)
        guess_composition = guess_composition_normalized or guess_composition_raw
        self.guess_composition_var.set(guess_composition)

        if not v["cache_file"].get().strip():
            raise ValueError("Please select a cache file.")

        cfg = MatchConfig(
            wavelength=float(v["wavelength"].get()),
            two_theta_tolerance=float(v["two_theta_tolerance"].get()),
            intensity_match_threshold=float(v["intensity_match_threshold"].get()),
            intensity_quality_near=float(v["intensity_quality_near"].get()),
            intensity_quality_floor=float(v["intensity_quality_floor"].get()),
            intensity_quality_decay=float(v["intensity_quality_decay"].get()),
            missing_peak_penalty=float(v["missing_peak_penalty"].get()),
            subclass_max_share=float(v["subclass_max_share"].get()),
            extra_peak_penalty=float(v["extra_peak_penalty"].get()),
            extra_peak_min_intensity=float(v["extra_peak_min_intensity"].get()),
            shared_peak_credit=float(v["shared_peak_credit"].get()),
            subclass_count=int(v["subclass_count"].get()),
            top_n=int(v["top_n"].get()),
            target_composition_known=bool(self.target_known_var.get()),
            target_composition=target_composition,
            compositional_guess_enabled=bool(self.guess_enabled_var.get()),
            compositional_guess_composition=guess_composition,
            excluded_elements=format_excluded_elements(excluded_elements),
            cache_file=Path(v["cache_file"].get().strip()),
            mmap_dir=(
                Path(v["mmap_dir"].get().strip()) if v["mmap_dir"].get().strip() else None
            ),
            nproc=int(v["nproc"].get()),
            ranges_per_process=int(v["ranges_per_process"].get()),
            extraction_buffer_size=self.cfg.extraction_buffer_size,
            rebuild_mmap_cache=bool(self.rebuild_cache_var.get()),
            perturbation_enabled=bool(self.perturb_enabled_var.get()),
            perturbation_mode=self.perturb_mode_var.get(),
            perturbation_range=(float(self.perturb_range_var.get())
                                if self.perturb_mode_var.get() == "range" else self.cfg.perturbation_range),
            perturbation_count=(int(self.perturb_count_var.get())
                                if self.perturb_mode_var.get() == "range" else self.cfg.perturbation_count),
            perturbation_shift=(float(self.perturb_shift_var.get())
                                if self.perturb_mode_var.get() == "single" else self.cfg.perturbation_shift),
        )

        validate_config(cfg)
        if not cfg.cache_file.is_file():
            raise ValueError("Could not find data folder: PXRD cache is missing. "
                             "Use ▶ to find it, browse, or enter a valid file path.")
        return cfg

    def _generate_perturbation_shifts(self, cfg: MatchConfig) -> np.ndarray:
        return perturbation_shifts(cfg)
