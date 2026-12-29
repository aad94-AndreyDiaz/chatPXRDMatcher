"""
pxrd_config.py
============================================================
MatchConfig: every setting that used to be a hard-coded module
constant in the three original scripts. Same defaults, editable
live from the GUI's Settings tab.
============================================================
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from multiprocessing import cpu_count
from pathlib import Path
from typing import Optional


@dataclass
class MatchConfig:
    # Instrument / experiment geometry
    wavelength: float = 1.5418
    two_theta_tolerance: float = 0.15

    # Intensity-quality curve
    intensity_match_threshold: float = 0.25
    intensity_quality_near: float = 0.60
    intensity_quality_floor: float = 0.05
    intensity_quality_decay: float = 3.0

    # Missing-peak penalty
    missing_peak_penalty: float = 1.0

    # Subclassification
    subclass_count: int = 5

    # Reporting
    top_n: int = 60
    target_composition_known: bool = False
    target_composition: str = "Fe3GeTe2"

    # File paths
    cache_file: Path = Path("/project/tyson/aad94/smallCukaCache.npz")
    composition_file: Path = Path("/project/tyson/aad94/cif_composition_list.csv")
    mmap_dir: Optional[Path] = None  # derived from cache_file if left None

    # Parallelism / performance
    nproc: int = min(int(os.environ.get("SLURM_CPUS_PER_TASK", cpu_count())), cpu_count())
    ranges_per_process: int = 4
    extraction_buffer_size: int = 16 * 1024 * 1024
    rebuild_mmap_cache: bool = False

    # Experimental-pattern perturbation experiments
    perturbation_enabled: bool = False
    perturbation_range: float = 0.30
    perturbation_count: int = 7

    def resolved_mmap_dir(self) -> Path:
        if self.mmap_dir is not None:
            return Path(self.mmap_dir)
        return Path(str(self.cache_file) + "_mmap")"""
pxrd_composition.py
============================================================
COMPOSITION LOOKUP
The cif->poscar conversion prefixes cached structure names with one
of these keys + "_" (e.g. "AlexConvHull_<name>"). The composition
CSV's filename column was never given this prefix. Sorted longest
first so a key that is itself a prefix of another key (AFLOW is a
prefix of AFLOW_ICSD) is never matched too early.
============================================================
"""

from __future__ import annotations

import csv
from pathlib import Path

CONVERSION_KEY_PREFIXES = sorted(
    [
        "AlexConvHull", "Alex1D", "Alex2D", "Alex3D",
        "MC3D", "COD", "MC2D", "MP", "RRUFF",
        "AFLOW_ICSD", "AFLOW", "OQMD",
        # The CIF->POSCAR converter's resolve_mp_key() fans "MP" out into
        # three sub-keys ("MP_mp_1234.vasp", "MP_mv_5678.vasp",
        # "MP_unknown_....vasp") instead of a flat "MP_" prefix. These
        # must come before the bare "MP" entry above (they do, since the
        # list is sorted longest-first) or stripping "MP_" alone leaves a
        # dangling "mp_"/"mv_"/"unknown_" that never matches the CSV.
        "MP_mp", "MP_mv", "MP_unknown", "MP_other",
    ],
    key=len,
    reverse=True,
)

# build_cif_composition_list.py (the script that produces the composition
# CSV) writes the path column as "full_file_path", not "filename". Accept
# either name so the lookup doesn't silently come back empty just because
# of which script generated the CSV.
FILENAME_COLUMN_CANDIDATES = ("filename", "full_file_path")


def normalize_filename(name: str) -> str:
    """
    Normalize a filename/structure identifier for lookup.

    Examples:
        /path/to/foo.cif       -> foo
        foo.vasp                -> foo
        OQMD_foo.vasp           -> OQMD_foo
        OQMD_structure_123      -> OQMD_structure_123
    """
    name = str(name).strip()

    # Remove directory
    name = name.rsplit("/", 1)[-1]

    # Remove extension
    if "." in name:
        name = name.rsplit(".", 1)[0]

    return name


def get_id(name: str) -> str:
    """
    Return the complete identifier without truncating it.
    """
    name = str(name).strip()

    if name.lower().endswith(".vasp"):
        name = name[:-5]

    return name


def strip_conversion_key(normalized_name: str) -> str:
    """
    Remove a conversion-source prefix for lookup purposes only.

    Example:
        OQMD_foo       -> foo
        AFLOW_foo      -> foo
        AFLOW_ICSD_foo -> foo
    """
    for key in CONVERSION_KEY_PREFIXES:
        prefix = key + "_"

        if normalized_name.startswith(prefix):
            return normalized_name[len(prefix):]

    return normalized_name


def generate_lookup_keys(name: str) -> list[str]:
    """
    Generate all reasonable identifiers that may refer to the same
    structure.

    This is the important bridge between CuKaAllPeaks, cached POSCAR
    names, CIF filenames, and the composition CSV.

    Example:

        OQMD_structure_7928078

    generates keys including:

        OQMD_structure_7928078
        structure_7928078
        OQMD_7928078
        7928078
    """

    normalized = normalize_filename(name)

    if not normalized:
        return []

    keys = []

    def add(value: str):
        value = value.strip()

        if value and value not in keys:
            keys.append(value)

    # Original exact identifier
    add(normalized)

    # Remove conversion prefix.
    stripped = strip_conversion_key(normalized)
    add(stripped)

    # --------------------------------------------------------
    # OQMD-specific bridge
    #
    # CuKaAllPeaks:
    #     OQMD_structure_7928078
    #
    # Possible CSV/CIF identifiers:
    #     OQMD_7928078
    #     structure_7928078
    #     7928078
    # --------------------------------------------------------
    if normalized.startswith("OQMD_structure_"):
        oqmd_id = normalized[len("OQMD_structure_"):]

        add(f"OQMD_{oqmd_id}")
        add(f"structure_{oqmd_id}")
        add(oqmd_id)

    # --------------------------------------------------------
    # Also handle the possibility that the input is already:
    #
    # OQMD_7928078
    # --------------------------------------------------------
    elif normalized.startswith("OQMD_"):
        oqmd_id = normalized[len("OQMD_"):]

        add(f"OQMD_structure_{oqmd_id}")

        if oqmd_id.startswith("structure_"):
            add(oqmd_id[len("structure_"):])

    return keys


def load_composition_lookup(
    composition_file: Path,
    log
) -> dict[str, str]:

    if not composition_file or not Path(composition_file).exists():
        log(
            "Composition file not found "
            f"(skipping compositions): {composition_file}"
        )
        return {}

    lookup: dict[str, str] = {}

    with open(
        composition_file,
        "r",
        encoding="utf-8",
        errors="replace",
        newline=""
    ) as f:

        reader = csv.DictReader(f)

        available = set(reader.fieldnames or [])

        filename_column = next(
            (c for c in FILENAME_COLUMN_CANDIDATES if c in available),
            None
        )

        missing = []
        if filename_column is None:
            missing.append("/".join(FILENAME_COLUMN_CANDIDATES))
        if "reduced_composition" not in available:
            missing.append("reduced_composition")

        if missing:
            log(
                "Composition CSV missing columns: "
                + ", ".join(missing)
                + " (skipping compositions)."
            )
            return {}

        for row in reader:

            filename = normalize_filename(row[filename_column])
            composition = row["reduced_composition"].strip()

            if not filename or not composition:
                continue

            # Store the exact CSV filename.
            lookup[filename] = composition

            # ------------------------------------------------
            # Also store aliases for this CSV filename.
            #
            # This means a CSV row such as:
            #
            #     7928078 -> Fe2O3
            #
            # can be found from:
            #
            #     OQMD_structure_7928078
            # ------------------------------------------------
            for alias in generate_lookup_keys(filename):
                lookup.setdefault(alias, composition)

    log(
        f"Loaded {len(lookup):,} filename/alias -> "
        "composition mappings."
    )

    return lookup


def get_composition(
    cached_name: str,
    composition_lookup: dict[str, str]
) -> str:

    # Generate every reasonable representation of the identifier.
    keys = generate_lookup_keys(cached_name)

    for key in keys:
        composition = composition_lookup.get(key)

        if composition is not None:
            return composition

    return "N/A"


def find_structures_by_composition(
    names,
    composition_lookup,
    target_composition
) -> list[int]:

    matches = []

    for index in range(names.size):

        full_name = str(names[index]).strip()

        composition = get_composition(
            full_name,
            composition_lookup
        )

        if composition == target_composition:
            matches.append(index)

    return matches"""
pxrd_gui_settings.py
============================================================
SettingsMixin: builds the Settings tab, collects/validates the
MatchConfig from the widgets, and generates the 2theta perturbation
shift list. Mixed into PXRDMatcherApp (pxrd_app.py).
============================================================
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

import tkinter as tk
from tkinter import ttk, filedialog

from pxrd_config import MatchConfig


class SettingsMixin:
    def _build_settings_tab(self):
        f = self.settings_tab
        self.vars: dict[str, tk.Variable] = {}

        def row(
            label,
            key,
            default,
            r,
            c=0,
            browse=False,
            save=False,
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

            var = tk.StringVar(value=str(default))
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
                    self._make_browse_save(var)
                    if save
                    else self._make_browse_open(var)
                )
                ttk.Button(
                    f,
                    text="...",
                    width=3,
                    command=cmd,
                ).grid(row=r, column=c * 3 + 2, pady=3)

            return var

        row(
            "Cache file (.npz):",
            "cache_file",
            self.cfg.cache_file,
            0,
            browse=True,
        )
        row(
            "Composition CSV:",
            "composition_file",
            self.cfg.composition_file,
            1,
            browse=True,
        )
        row(
            "Mmap dir (blank = auto):",
            "mmap_dir",
            "",
            2,
        )

        row(
            "Wavelength (A):",
            "wavelength",
            self.cfg.wavelength,
            3,
        )
        row(
            "2theta tolerance (deg):",
            "two_theta_tolerance",
            self.cfg.two_theta_tolerance,
            4,
        )
        row(
            "Subclass strata count:",
            "subclass_count",
            self.cfg.subclass_count,
            5,
        )
        row(
            "Top N to report:",
            "top_n",
            self.cfg.top_n,
            6,
        )

        row(
            "Intensity match threshold:",
            "intensity_match_threshold",
            self.cfg.intensity_match_threshold,
            3,
            c=1,
        )
        row(
            "Intensity quality (near):",
            "intensity_quality_near",
            self.cfg.intensity_quality_near,
            4,
            c=1,
        )
        row(
            "Intensity quality (floor):",
            "intensity_quality_floor",
            self.cfg.intensity_quality_floor,
            5,
            c=1,
        )
        row(
            "Intensity quality decay:",
            "intensity_quality_decay",
            self.cfg.intensity_quality_decay,
            6,
            c=1,
        )
        row(
            "Missing-peak penalty:",
            "missing_peak_penalty",
            self.cfg.missing_peak_penalty,
            7,
            c=1,
        )

        row(
            "Worker processes:",
            "nproc",
            self.cfg.nproc,
            8,
        )
        row(
            "Ranges per process:",
            "ranges_per_process",
            self.cfg.ranges_per_process,
            9,
        )

        self.rebuild_cache_var = tk.BooleanVar(
            value=self.cfg.rebuild_mmap_cache
        )
        ttk.Checkbutton(
            f,
            text="Force rebuild of memory-mapped cache",
            variable=self.rebuild_cache_var,
        ).grid(
            row=10,
            column=0,
            columnspan=2,
            sticky="w",
            pady=(6, 3),
        )

        # --------------------------------------------------------
        # Experimental pattern perturbation section
        # --------------------------------------------------------
        ttk.Separator(
            f,
            orient="horizontal",
        ).grid(
            row=11,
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
            row=12,
            column=0,
            columnspan=6,
            sticky="we",
            pady=(0, 8),
        )

        self.perturb_enabled_var = tk.BooleanVar(
            value=self.cfg.perturbation_enabled
        )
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

        ttk.Label(
            perturb_frame,
            text="Maximum 2theta shift (± degrees):",
        ).grid(
            row=1,
            column=0,
            sticky="w",
            padx=(0, 6),
            pady=3,
        )

        self.perturb_range_var = tk.StringVar(
            value=str(self.cfg.perturbation_range)
        )
        ttk.Entry(
            perturb_frame,
            textvariable=self.perturb_range_var,
            width=16,
        ).grid(
            row=1,
            column=1,
            sticky="w",
            pady=3,
            padx=(0, 20),
        )

        ttk.Label(
            perturb_frame,
            text="Number of runs:",
        ).grid(
            row=1,
            column=2,
            sticky="w",
            padx=(0, 6),
            pady=3,
        )

        self.perturb_count_var = tk.StringVar(
            value=str(self.cfg.perturbation_count)
        )
        ttk.Entry(
            perturb_frame,
            textvariable=self.perturb_count_var,
            width=16,
        ).grid(
            row=1,
            column=3,
            sticky="w",
            pady=3,
        )

        ttk.Label(
            perturb_frame,
            text=(
                "Example: ±0.30° with 7 runs produces "
                "-0.30°, -0.20°, -0.10°, 0°, +0.10°, +0.20°, +0.30°. "
                "Each shift is a separate full PXRD matching run and gets "
                "its own Results tab, figure, and CSV."
            ),
            wraplength=1000,
            justify=tk.LEFT,
        ).grid(
            row=2,
            column=0,
            columnspan=4,
            sticky="w",
            pady=(5, 0),
        )

        # --------------------------------------------------------
        # Target composition
        # --------------------------------------------------------
        ttk.Separator(
            f,
            orient="horizontal",
        ).grid(
            row=13,
            column=0,
            columnspan=6,
            sticky="we",
            pady=8,
        )

        self.target_known_var = tk.BooleanVar(
            value=self.cfg.target_composition_known
        )
        ttk.Checkbutton(
            f,
            text=(
                "I know the material's identity -- call out "
                "this exact composition:"
            ),
            variable=self.target_known_var,
        ).grid(
            row=14,
            column=0,
            columnspan=3,
            sticky="w",
        )

        self.target_composition_var = tk.StringVar(
            value=self.cfg.target_composition
        )
        ttk.Entry(
            f,
            textvariable=self.target_composition_var,
            width=30,
        ).grid(
            row=14,
            column=3,
            sticky="w",
        )

        ttk.Label(
            f,
            text=(
                "Output figure path (blank = alongside experimental file; "
                "perturbation runs automatically receive unique shift suffixes):"
            ),
        ).grid(
            row=15,
            column=0,
            columnspan=4,
            sticky="w",
            pady=(10, 3),
        )

        self.output_fig_var = tk.StringVar(value="")
        ttk.Entry(
            f,
            textvariable=self.output_fig_var,
            width=48,
        ).grid(
            row=16,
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
        ).grid(row=16, column=2)

        ttk.Label(
            f,
            text=(
                "Output match-list CSV path (blank = alongside experimental file; "
                "perturbation runs automatically receive unique shift suffixes):"
            ),
        ).grid(
            row=17,
            column=0,
            columnspan=4,
            sticky="w",
            pady=(10, 3),
        )

        self.output_matchlist_var = tk.StringVar(value="")
        ttk.Entry(
            f,
            textvariable=self.output_matchlist_var,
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
                self.output_matchlist_var,
                csv=True,
            ),
        ).grid(row=18, column=2)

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

        cfg = MatchConfig(
            wavelength=float(v["wavelength"].get()),
            two_theta_tolerance=float(
                v["two_theta_tolerance"].get()
            ),
            intensity_match_threshold=float(
                v["intensity_match_threshold"].get()
            ),
            intensity_quality_near=float(
                v["intensity_quality_near"].get()
            ),
            intensity_quality_floor=float(
                v["intensity_quality_floor"].get()
            ),
            intensity_quality_decay=float(
                v["intensity_quality_decay"].get()
            ),
            missing_peak_penalty=float(
                v["missing_peak_penalty"].get()
            ),
            subclass_count=int(v["subclass_count"].get()),
            top_n=int(v["top_n"].get()),
            target_composition_known=bool(
                self.target_known_var.get()
            ),
            target_composition=self.target_composition_var.get().strip(),
            cache_file=Path(v["cache_file"].get()),
            composition_file=Path(v["composition_file"].get()),
            mmap_dir=(
                Path(v["mmap_dir"].get())
                if v["mmap_dir"].get().strip()
                else None
            ),
            nproc=int(v["nproc"].get()),
            ranges_per_process=int(
                v["ranges_per_process"].get()
            ),
            rebuild_mmap_cache=bool(
                self.rebuild_cache_var.get()
            ),
            perturbation_enabled=bool(
                self.perturb_enabled_var.get()
            ),
            perturbation_range=float(
                self.perturb_range_var.get()
            ),
            perturbation_count=int(
                self.perturb_count_var.get()
            ),
        )

        if cfg.wavelength <= 0:
            raise ValueError("Wavelength must be greater than zero.")

        if cfg.two_theta_tolerance <= 0:
            raise ValueError("2theta tolerance must be greater than zero.")

        if cfg.subclass_count < 1:
            raise ValueError("Subclass strata count must be at least 1.")

        if cfg.top_n < 1:
            raise ValueError("Top N must be at least 1.")

        if cfg.nproc < 1:
            raise ValueError("Worker processes must be at least 1.")

        if cfg.ranges_per_process < 1:
            raise ValueError("Ranges per process must be at least 1.")

        if cfg.perturbation_range < 0:
            raise ValueError(
                "Maximum 2theta shift must be zero or greater."
            )

        if cfg.perturbation_count < 1:
            raise ValueError("Number of perturbation runs must be at least 1.")

        return cfg

    def _generate_perturbation_shifts(self, cfg: MatchConfig) -> np.ndarray:
        if not cfg.perturbation_enabled:
            return np.asarray([0.0], dtype=np.float64)

        if cfg.perturbation_count == 1:
            # One requested run means the unshifted experimental pattern.
            return np.asarray([0.0], dtype=np.float64)

        return np.linspace(
            -abs(float(cfg.perturbation_range)),
            abs(float(cfg.perturbation_range)),
            int(cfg.perturbation_count),
            dtype=np.float64,
        )

    # ---------------- run handling ----------------"""
pxrd_pipeline.py
============================================================
PIPELINE RESULT + TOP-LEVEL PIPELINE
Ties parsing -> composition lookup -> cache extraction -> numba
worker-pool scoring together into one run, exactly as before.
============================================================
"""

from __future__ import annotations

import gc
import time
from dataclasses import dataclass
from multiprocessing import get_context
from pathlib import Path
from typing import Optional

import numpy as np

from pxrd_cache import extract_cache_members_streaming, make_peak_balanced_ranges, mmap_paths, open_parent_memmaps
from pxrd_composition import find_structures_by_composition, get_composition, get_id, load_composition_lookup
from pxrd_config import MatchConfig
from pxrd_parsing import compute_experimental_d_windows, load_and_normalize_experimental
from pxrd_scoring import (
    initialize_worker,
    merge_target_beat_counts,
    merge_worker_top_results,
    precompile_numba_functions,
    process_structure_range,
    score_subclass,
)


@dataclass
class PipelineResult:
    exp_theta: np.ndarray
    exp_d: np.ndarray
    exp_display: np.ndarray
    two_theta_shift: float
    top_rows: list  # (rank, display_id, full_name, score, composition, structure_index)
    target_report: Optional[list]
    number_of_structures: int
    offsets: np.ndarray
    flat_d: np.ndarray
    flat_i: np.ndarray
    wavelength: float
    cfg: MatchConfig
    scoring_elapsed: float
    total_elapsed: float


def run_matching_pipeline(
    cfg: MatchConfig,
    exp_path: Path,
    log,
    progress_cb,
    two_theta_shift: float = 0.0,
) -> PipelineResult:
    total_start = time.time()

    log("========================================")
    log("PXRD GUI -- normalize + subclass match + visualize")
    log(f"Experimental file: {exp_path}")
    log(f"2theta perturbation: {two_theta_shift:+.6f} deg")
    log(f"NPZ cache:         {cfg.cache_file}")
    log(f"Subclass strata:   {cfg.subclass_count}")
    log(
        f"Target composition: "
        f"{cfg.target_composition if cfg.target_composition_known else '(none -- switch is OFF)'}"
    )
    log(f"Processes:          {cfg.nproc}")
    log("========================================")

    if cfg.nproc < 1:
        raise ValueError("Number of processes must be at least one.")

    log("Parsing + normalizing experimental pattern...")
    exp = load_and_normalize_experimental(exp_path)

    # Apply the perturbation in 2theta space before converting to d-spacing.
    # Intensities are unchanged; only peak positions move.
    base_theta = np.asarray(exp["theta"], dtype=np.float32)
    base_norm_i = np.asarray(exp["norm_intensity"], dtype=np.float32)
    base_display = np.asarray(exp["display_intensity"], dtype=np.float32)

    shifted_theta = base_theta.astype(np.float64) + float(two_theta_shift)
    valid = np.isfinite(shifted_theta) & (shifted_theta > 0.0)

    exp_theta = np.ascontiguousarray(shifted_theta[valid], dtype=np.float32)
    exp_i = np.ascontiguousarray(base_norm_i[valid], dtype=np.float32)
    exp_display = np.ascontiguousarray(base_display[valid], dtype=np.float32)

    if exp_theta.size == 0:
        raise ValueError(
            f"The {two_theta_shift:+.6f} degree 2theta shift moved all "
            "experimental points to <= 0 degrees."
        )

    log(f"Experimental peaks after shift: {exp_theta.size:,}")

    exp_d, exp_tol_minus, exp_tol_plus = compute_experimental_d_windows(
        exp_theta, cfg.two_theta_tolerance, cfg.wavelength
    )

    composition_lookup = load_composition_lookup(cfg.composition_file, log)

    subclass_edges = np.linspace(
        float(np.min(exp_d)),
        float(np.max(exp_d)),
        cfg.subclass_count + 1,
    )
    subclass_edges[0] -= 1e-6
    subclass_edges[-1] += 1e-6

    extract_cache_members_streaming(cfg, log)
    flat_d, flat_i, offsets, names, cached_wavelength = open_parent_memmaps(cfg)
    number_of_structures = names.size
    log(f"Cached structures:  {number_of_structures:,}")

    target_indices: list[int] = []
    if cfg.target_composition_known:
        log(f"Searching cache for composition '{cfg.target_composition}'...")
        target_indices = find_structures_by_composition(
            names, composition_lookup, cfg.target_composition
        )
        log(
            f"Found {len(target_indices):,} cached structure(s) "
            f"with composition '{cfg.target_composition}'."
        )
    else:
        log("Target composition switch is OFF -- skipping target-composition search.")

    n_targets = len(target_indices)
    target_scores = np.zeros((1, n_targets), dtype=np.float64)

    for i, structure_index in enumerate(target_indices):
        peak_start = int(offsets[structure_index])
        peak_end = int(offsets[structure_index + 1])
        score = score_subclass(
            exp_d,
            exp_i,
            exp_tol_minus,
            exp_tol_plus,
            flat_d,
            flat_i,
            peak_start,
            peak_end,
            cfg.intensity_match_threshold,
            cfg.intensity_quality_near,
            cfg.intensity_quality_floor,
            cfg.intensity_quality_decay,
            cfg.missing_peak_penalty,
            subclass_edges,
        )
        target_scores[0, i] = score

    requested_ranges = cfg.nproc * cfg.ranges_per_process
    structure_ranges = make_peak_balanced_ranges(offsets, requested_ranges)
    if not structure_ranges:
        raise RuntimeError("No nonempty cache ranges were created.")

    log(f"Worker ranges:      {len(structure_ranges):,}")

    del flat_d, flat_i
    gc.collect()

    log("Precompiling Numba scoring functions...")
    precompile_numba_functions(cfg)

    scoring_start = time.time()
    log("Starting worker pool (subclass method)...")

    context = get_context("fork")
    worker_results = []
    mmap_dir_str = str(cfg.resolved_mmap_dir())

    with context.Pool(
        processes=cfg.nproc,
        initializer=initialize_worker,
        initargs=(
            mmap_dir_str,
            exp_d,
            exp_i,
            exp_tol_minus,
            exp_tol_plus,
            target_scores,
            subclass_edges,
            cfg.intensity_match_threshold,
            cfg.intensity_quality_near,
            cfg.intensity_quality_floor,
            cfg.intensity_quality_decay,
            cfg.missing_peak_penalty,
            cfg.top_n,
        ),
        maxtasksperchild=8,
    ) as pool:
        completed = 0
        for result in pool.imap_unordered(
            process_structure_range,
            structure_ranges,
            chunksize=1,
        ):
            worker_results.append(result)
            completed += 1
            log(
                f"Range {completed:,}/{len(structure_ranges):,} | "
                f"structures {result['start']:,}:{result['end']:,} | "
                f"PID {result['pid']} | {result['elapsed']:,.2f} sec"
            )
            progress_cb(completed, len(structure_ranges))

    scoring_elapsed = time.time() - scoring_start

    top_results = merge_worker_top_results(worker_results, cfg.top_n)
    target_beat_counts = merge_target_beat_counts(worker_results, n_targets)

    flat_d, flat_i, offsets, names, _ = open_parent_memmaps(cfg)

    target_report = None
    if cfg.target_composition_known:
        target_report = []
        for i, structure_index in enumerate(target_indices):
            full_name = str(names[structure_index]).strip()
            display_id = get_id(full_name)
            score = target_scores[0, i]
            rank = int(target_beat_counts[i]) + 1
            percentile = 100.0 * (1.0 - (rank - 1) / number_of_structures)
            target_report.append(
                {
                    "display_id": display_id,
                    "full_name": full_name,
                    "score": float(score),
                    "rank": rank,
                    "of": number_of_structures,
                    "percentile": percentile,
                    "structure_index": structure_index,
                }
            )

    top_rows = []
    for rank, (score, structure_index) in enumerate(
        top_results[:cfg.top_n],
        start=1,
    ):
        full_name = str(names[structure_index]).strip()
        display_id = get_id(full_name)
        composition = get_composition(full_name, composition_lookup)
        top_rows.append(
            (
                rank,
                display_id,
                full_name,
                float(score),
                composition,
                int(structure_index),
            )
        )

    total_elapsed = time.time() - total_start

    log("")
    log("========================================")
    log(f"2theta shift: {two_theta_shift:+.6f} deg")
    log(f"Scoring time:  {scoring_elapsed:,.2f} seconds")
    log(f"Total time:    {total_elapsed:,.2f} seconds")
    log("========================================")

    return PipelineResult(
        exp_theta=exp_theta,
        exp_d=np.asarray(exp_d, dtype=np.float64),
        exp_display=exp_display,
        two_theta_shift=float(two_theta_shift),
        top_rows=top_rows,
        target_report=target_report,
        number_of_structures=number_of_structures,
        offsets=offsets,
        flat_d=flat_d,
        flat_i=flat_i,
        wavelength=cached_wavelength,
        cfg=cfg,
        scoring_elapsed=scoring_elapsed,
        total_elapsed=total_elapsed,
    )"""
pxrd_scoring.py
============================================================
NUMBA PRIMITIVES  (verbatim from the subclass matching script --
all inputs are explicit arguments, nothing hard-coded, so these are
reused unmodified)  +  WORKER GLOBALS / POOL FUNCTIONS
(populated once per worker process by initialize_worker; all
scoring settings are passed in explicitly rather than read from
module constants, so this is safe to reconfigure between GUI runs)
============================================================
"""

from __future__ import annotations

import heapq
import os
import time
from pathlib import Path

import numpy as np
from numba import njit, set_num_threads

from pxrd_cache import mmap_paths
from pxrd_config import MatchConfig


@njit(inline="always")
def lower_bound_peak(values: np.ndarray, start: int, end: int, target: float) -> int:
    left, right = start, end
    while left < right:
        middle = (left + right) // 2
        if values[middle] < target:
            left = middle + 1
        else:
            right = middle
    return left


@njit(inline="always")
def intensity_match_quality(exp_intensity, sim_intensity, thr, near, floor, decay) -> float:
    if exp_intensity <= 0.0:
        return 0.0
    relative_difference = abs(sim_intensity - exp_intensity) / exp_intensity
    if relative_difference <= thr:
        return 1.0 - (relative_difference / thr) * (1.0 - near)
    excess = relative_difference - thr
    quality = near * np.exp(-decay * excess)
    if quality < floor:
        quality = floor
    return quality


@njit
def score_subclass(
    exp_d, exp_intensity, exp_tol_minus, exp_tol_plus,
    flat_d, flat_intensity, peak_start, peak_end,
    thr, near, floor, decay, missing_penalty,
    subclass_edges,
) -> float:
    n_sim = peak_end - peak_start
    n_exp = exp_d.size
    if n_sim <= 0 or n_exp == 0:
        return 0.0

    n_subclasses = subclass_edges.size - 1
    subclass_points = np.zeros(n_subclasses, dtype=np.float64)
    subclass_counts = np.zeros(n_subclasses, dtype=np.int64)

    for ei in range(n_exp):
        exp_i_val = exp_intensity[ei]
        if exp_i_val <= 0.0:
            continue
        target_d = exp_d[ei]

        sc = 0
        for k in range(n_subclasses):
            if subclass_edges[k] <= target_d <= subclass_edges[k + 1]:
                sc = k
                break

        tol_minus = exp_tol_minus[ei]
        tol_plus = exp_tol_plus[ei]
        window_lo = target_d - tol_minus
        window_hi = target_d + tol_plus
        window_start = lower_bound_peak(flat_d, peak_start, peak_end, window_lo)
        window_end = lower_bound_peak(flat_d, window_start, peak_end, window_hi)
        while window_end < peak_end and flat_d[window_end] <= window_hi:
            window_end += 1

        best_quality = -1.0
        found = False
        for gi in range(window_start, window_end):
            sim_i_val = flat_intensity[gi]
            if sim_i_val <= 0.0:
                continue
            found = True
            difference = flat_d[gi] - target_d
            if difference < 0.0:
                local_tol, distance = tol_minus, -difference
            else:
                local_tol, distance = tol_plus, difference
            position_weight = max(0.0, 1.0 - distance / local_tol)
            quality = intensity_match_quality(exp_i_val, sim_i_val, thr, near, floor, decay)
            combined = position_weight * quality
            if combined > best_quality:
                best_quality = combined

        subclass_counts[sc] += 1
        if found:
            subclass_points[sc] += best_quality
        else:
            subclass_points[sc] -= missing_penalty

    total = 0.0
    active = 0
    for k in range(n_subclasses):
        if subclass_counts[k] > 0:
            total += subclass_points[k] / subclass_counts[k]
            active += 1

    if active == 0:
        return 0.0
    return total / active


@njit
def score_range_keep_top_n_subclass(
    exp_d, exp_intensity, exp_tol_minus, exp_tol_plus,
    flat_d, flat_intensity, offsets, structure_start, structure_end,
    thr, near, floor, decay, missing_penalty,
    top_n, target_scores, subclass_edges,
):
    local_scores = np.full(top_n, -np.inf, dtype=np.float32)
    local_indices = np.full(top_n, -1, dtype=np.int64)
    local_count = 0

    n_targets = target_scores.shape[1]
    target_beat_counts = np.zeros(n_targets, dtype=np.int64)

    for structure_index in range(structure_start, structure_end):
        peak_start = int(offsets[structure_index])
        peak_end = int(offsets[structure_index + 1])

        score = score_subclass(
            exp_d, exp_intensity, exp_tol_minus, exp_tol_plus,
            flat_d, flat_intensity, peak_start, peak_end,
            thr, near, floor, decay, missing_penalty, subclass_edges,
        )

        for target_index in range(n_targets):
            if score > target_scores[0, target_index]:
                target_beat_counts[target_index] += 1

        if local_count < top_n:
            position = local_count
            local_count += 1
        elif score > local_scores[top_n - 1]:
            position = top_n - 1
        else:
            continue
        while position > 0 and score > local_scores[position - 1]:
            local_scores[position] = local_scores[position - 1]
            local_indices[position] = local_indices[position - 1]
            position -= 1
        local_scores[position] = score
        local_indices[position] = structure_index

    return local_scores, local_indices, local_count, target_beat_counts


# ============================================================
# WORKER GLOBALS + POOL FUNCTIONS
# ============================================================

WORKER_FLAT_D = None
WORKER_FLAT_I = None
WORKER_OFFSETS = None
WORKER_EXP_D = None
WORKER_EXP_I = None
WORKER_EXP_TOL_MINUS = None
WORKER_EXP_TOL_PLUS = None
WORKER_TARGET_SCORES = None
WORKER_SUBCLASS_EDGES = None
WORKER_THR = None
WORKER_NEAR = None
WORKER_FLOOR = None
WORKER_DECAY = None
WORKER_MISSING_PENALTY = None
WORKER_TOP_N = None


def initialize_worker(mmap_dir_str, exp_d, exp_i, exp_tol_minus, exp_tol_plus,
                       target_scores, subclass_edges,
                       thr, near, floor, decay, missing_penalty, top_n):
    global WORKER_FLAT_D, WORKER_FLAT_I, WORKER_OFFSETS
    global WORKER_EXP_D, WORKER_EXP_I, WORKER_EXP_TOL_MINUS, WORKER_EXP_TOL_PLUS
    global WORKER_TARGET_SCORES, WORKER_SUBCLASS_EDGES
    global WORKER_THR, WORKER_NEAR, WORKER_FLOOR, WORKER_DECAY, WORKER_MISSING_PENALTY, WORKER_TOP_N

    set_num_threads(1)
    paths = mmap_paths(Path(mmap_dir_str))
    WORKER_FLAT_D = np.load(paths["flat_d"], mmap_mode="r", allow_pickle=False)
    WORKER_FLAT_I = np.load(paths["flat_i"], mmap_mode="r", allow_pickle=False)
    WORKER_OFFSETS = np.load(paths["offsets"], mmap_mode="r", allow_pickle=False)

    WORKER_EXP_D = np.ascontiguousarray(exp_d, dtype=np.float32)
    WORKER_EXP_I = np.ascontiguousarray(exp_i, dtype=np.float32)
    WORKER_EXP_TOL_MINUS = np.ascontiguousarray(exp_tol_minus, dtype=np.float32)
    WORKER_EXP_TOL_PLUS = np.ascontiguousarray(exp_tol_plus, dtype=np.float32)
    WORKER_TARGET_SCORES = np.ascontiguousarray(target_scores, dtype=np.float64)
    WORKER_SUBCLASS_EDGES = np.ascontiguousarray(subclass_edges, dtype=np.float64)

    WORKER_THR = thr
    WORKER_NEAR = near
    WORKER_FLOOR = floor
    WORKER_DECAY = decay
    WORKER_MISSING_PENALTY = missing_penalty
    WORKER_TOP_N = top_n


def process_structure_range(structure_range):
    structure_start, structure_end = structure_range
    start_time = time.time()

    scores, indices, count, target_beat_counts = score_range_keep_top_n_subclass(
        WORKER_EXP_D, WORKER_EXP_I, WORKER_EXP_TOL_MINUS, WORKER_EXP_TOL_PLUS,
        WORKER_FLAT_D, WORKER_FLAT_I, WORKER_OFFSETS, structure_start, structure_end,
        WORKER_THR, WORKER_NEAR, WORKER_FLOOR, WORKER_DECAY,
        WORKER_MISSING_PENALTY, WORKER_TOP_N, WORKER_TARGET_SCORES, WORKER_SUBCLASS_EDGES,
    )

    elapsed = time.time() - start_time
    return {
        "start": structure_start, "end": structure_end,
        "scores": scores, "indices": indices, "count": count,
        "target_beat_counts": target_beat_counts, "elapsed": elapsed, "pid": os.getpid(),
    }


def merge_worker_top_results(worker_results, top_n: int):
    heap = []
    for result in worker_results:
        scores = result["scores"]
        indices = result["indices"]
        count = result["count"]
        for k in range(int(count)):
            score = float(scores[k])
            structure_index = int(indices[k])
            candidate = (score, structure_index)
            if len(heap) < top_n:
                heapq.heappush(heap, candidate)
            elif score > heap[0][0]:
                heapq.heapreplace(heap, candidate)
    return sorted(heap, key=lambda item: item[0], reverse=True)


def merge_target_beat_counts(worker_results, number_of_targets: int) -> np.ndarray:
    totals = np.zeros(number_of_targets, dtype=np.int64)
    for result in worker_results:
        totals += result["target_beat_counts"]
    return totals


def precompile_numba_functions(cfg: MatchConfig):
    dummy_exp_d = np.asarray([1.0], dtype=np.float32)
    dummy_exp_i = np.asarray([1.0], dtype=np.float32)
    dummy_tol = np.asarray([0.01], dtype=np.float32)
    dummy_flat_d = np.asarray([1.0], dtype=np.float32)
    dummy_flat_i = np.asarray([1.0], dtype=np.float32)
    dummy_offsets = np.asarray([0, 1], dtype=np.int64)
    dummy_targets = np.full((1, 1), -1e9, dtype=np.float64)
    dummy_edges = np.linspace(0.5, 1.5, cfg.subclass_count + 1)

    score_range_keep_top_n_subclass(
        dummy_exp_d, dummy_exp_i, dummy_tol, dummy_tol,
        dummy_flat_d, dummy_flat_i, dummy_offsets, 0, 1,
        cfg.intensity_match_threshold, cfg.intensity_quality_near,
        cfg.intensity_quality_floor, cfg.intensity_quality_decay,
        cfg.missing_peak_penalty, 1, dummy_targets, dummy_edges,
    )"""
pxrd_cache.py
============================================================
CACHE MMAP EXTRACTION / VALIDATION  (parameterized on cfg instead
of module-level constants, logic otherwise unchanged from the
matching script)
============================================================
"""

from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path

import numpy as np

from pxrd_config import MatchConfig


def mmap_paths(mmap_dir: Path) -> dict[str, Path]:
    return {
        "flat_d": mmap_dir / "flat_d.npy",
        "flat_i": mmap_dir / "flat_i.npy",
        "offsets": mmap_dir / "offsets.npy",
        "names": mmap_dir / "names.npy",
        "wavelength": mmap_dir / "wavelength.npy",
    }


def mmap_cache_is_valid(mmap_dir: Path, wavelength: float) -> bool:
    paths = mmap_paths(mmap_dir)
    if not mmap_dir.is_dir():
        return False
    for p in paths.values():
        if not p.is_file():
            return False
    try:
        flat_d = np.load(paths["flat_d"], mmap_mode="r", allow_pickle=False)
        flat_i = np.load(paths["flat_i"], mmap_mode="r", allow_pickle=False)
        offsets = np.load(paths["offsets"], mmap_mode="r", allow_pickle=False)
        names = np.load(paths["names"], mmap_mode="r", allow_pickle=False)
        wl = np.load(paths["wavelength"], mmap_mode="r", allow_pickle=False)
        valid = (
            flat_d.ndim == 1 and flat_i.ndim == 1 and offsets.ndim == 1 and names.ndim == 1
            and flat_d.size == flat_i.size and offsets.size == names.size + 1
            and offsets.size > 0 and int(offsets[0]) == 0 and int(offsets[-1]) == flat_d.size
            and wl.size >= 1
            and np.isclose(float(wl.reshape(-1)[0]), wavelength, rtol=0.0, atol=1e-7)
        )
        del flat_d, flat_i, offsets, names, wl
        return bool(valid)
    except Exception:
        return False


def extract_cache_members_streaming(cfg: MatchConfig, log) -> None:
    cache_file = Path(cfg.cache_file)
    mmap_dir = cfg.resolved_mmap_dir()
    if not cache_file.exists():
        raise FileNotFoundError(f"Cache file not found: {cache_file}")
    if not cfg.rebuild_mmap_cache and mmap_cache_is_valid(mmap_dir, cfg.wavelength):
        log(f"Using existing memory-mapped cache: {mmap_dir}")
        return

    temporary_dir = Path(str(mmap_dir) + f".building_{os.getpid()}")
    if temporary_dir.exists():
        shutil.rmtree(temporary_dir, ignore_errors=True)
    temporary_dir.mkdir(parents=True, exist_ok=False)

    required_members = {"flat_d.npy", "flat_i.npy", "offsets.npy", "names.npy", "wavelength.npy"}
    log("Extracting cache arrays with bounded streaming I/O...")

    try:
        with zipfile.ZipFile(cache_file, mode="r") as archive:
            available = set(archive.namelist())
            missing = required_members - available
            if missing:
                raise KeyError("Cache is missing required members: " + ", ".join(sorted(missing)))
            for member_name in sorted(required_members):
                destination = temporary_dir / member_name
                member_info = archive.getinfo(member_name)
                log(f"  Extracting {member_name}: {member_info.file_size / (1024 ** 3):,.2f} GiB")
                with archive.open(member_info, mode="r") as source:
                    with open(destination, mode="wb", buffering=0) as output:
                        while True:
                            block = source.read(cfg.extraction_buffer_size)
                            if not block:
                                break
                            output.write(block)

        if mmap_dir.exists():
            shutil.rmtree(mmap_dir, ignore_errors=True)
        os.replace(temporary_dir, mmap_dir)

        if not mmap_cache_is_valid(mmap_dir, cfg.wavelength):
            raise RuntimeError("Extracted memory-mapped cache failed validation.")
        log("Memory-mapped cache extraction complete.")
    except Exception:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise


def open_parent_memmaps(cfg: MatchConfig):
    paths = mmap_paths(cfg.resolved_mmap_dir())
    flat_d = np.load(paths["flat_d"], mmap_mode="r", allow_pickle=False)
    flat_i = np.load(paths["flat_i"], mmap_mode="r", allow_pickle=False)
    offsets = np.load(paths["offsets"], mmap_mode="r", allow_pickle=False)
    names = np.load(paths["names"], mmap_mode="r", allow_pickle=False)
    wavelength = np.load(paths["wavelength"], mmap_mode="r", allow_pickle=False)

    cached_wavelength = float(wavelength.reshape(-1)[0])
    if not np.isclose(cached_wavelength, cfg.wavelength, rtol=0.0, atol=1e-7):
        raise ValueError(
            f"Wavelength mismatch:\n  Settings: {cfg.wavelength}\n  Cache:    {cached_wavelength}\n"
            f"Fix the Wavelength field in Settings to match the cache."
        )
    if flat_d.size != flat_i.size:
        raise ValueError("flat_d and flat_i have different lengths.")
    if offsets.size != names.size + 1:
        raise ValueError("offsets and names have incompatible lengths.")
    if int(offsets[-1]) != flat_d.size:
        raise ValueError("Final offset does not equal the number of cached peaks.")

    return flat_d, flat_i, offsets, names, cached_wavelength


def make_peak_balanced_ranges(offsets: np.ndarray, requested_ranges: int) -> list[tuple[int, int]]:
    number_of_structures = offsets.size - 1
    if number_of_structures <= 0:
        return []
    requested_ranges = max(1, min(requested_ranges, number_of_structures))
    total_peaks = int(offsets[-1])
    if total_peaks <= 0:
        chunk_size = (number_of_structures + requested_ranges - 1) // requested_ranges
        return [(s, min(s + chunk_size, number_of_structures)) for s in range(0, number_of_structures, chunk_size)]

    boundaries = [0]
    for part in range(1, requested_ranges):
        target_peak = (total_peaks * part) // requested_ranges
        boundary = int(np.searchsorted(offsets, target_peak, side="left"))
        boundary = max(boundary, boundaries[-1] + 1)
        boundary = min(boundary, number_of_structures)
        if boundary > boundaries[-1]:
            boundaries.append(boundary)
    if boundaries[-1] != number_of_structures:
        boundaries.append(number_of_structures)

    return [(boundaries[i], boundaries[i + 1]) for i in range(len(boundaries) - 1) if boundaries[i + 1] > boundaries[i]]


def get_pattern_for_structure(structure_index: int, offsets, flat_d, flat_i, wavelength: float):
    """Same transform as the visualization script's get_pattern(): pull
    a structure's cached (d, sqrt-intensity) peaks, convert d back to
    2theta at the given wavelength, and rescale intensity to 0-100 for
    plotting.

    Returns (twotheta, d, intensity_sqrt_scale_0_100), all aligned
    element-for-element (sorted by 2theta). 'd' is the raw cached
    d-spacing (wavelength-independent) so callers can plot against
    d instead of 2theta without re-deriving it."""
    start = int(offsets[structure_index])
    end = int(offsets[structure_index + 1])
    d = np.asarray(flat_d[start:end], dtype=np.float64)
    intensity = np.asarray(flat_i[start:end], dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        theta = np.degrees(np.arcsin(np.clip(wavelength / (2.0 * d), -1.0, 1.0)))
    twotheta = 2.0 * theta
    if intensity.size and intensity.max() > 0:
        intensity = intensity / intensity.max() * 100.0
    order = np.argsort(twotheta)
    return twotheta[order], d[order], intensity[order]


def to_intensity_scale(y_sqrt_scale: np.ndarray) -> np.ndarray:
    """Convert a 0-100 sqrt(I/Imax)-scaled trace back to a 0-100
    linear-intensity-scaled trace: I/Imax*100 = (y_sqrt/100)**2 * 100.
    Both experimental and cached traces are stored in sqrt-scale (see
    normalize_intensity / get_pattern_for_structure docstrings), so
    the same transform applies to either."""
    y = np.asarray(y_sqrt_scale, dtype=np.float64)
    if y.size == 0:
        return y
    return np.square(y) / 100.0