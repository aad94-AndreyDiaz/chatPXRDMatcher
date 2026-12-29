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

import numpy as np

from pxrd_elements import DEFAULT_EXCLUDED_ELEMENTS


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

    # Subclass guards (see pxrd_scoring.score_subclass).
    # These protect against skewed samples being matched by structures that
    # simply have a huge number of peaks inside the same subclass(es).
    subclass_max_share: float = 0.35  # max fraction of score any one stratum may carry
    extra_peak_penalty: float = 0.50  # weight of unexplained-simulated-peak penalty
    extra_peak_min_intensity: float = 0.10  # sim peaks below this (sqrt scale, 0-1) are ignored
    shared_peak_credit: float = 0.50  # credit multiplier when re-using a claimed sim peak

    # Subclassification
    subclass_count: int = 5

    # Reporting
    top_n: int = 60
    target_composition_known: bool = False
    target_composition: str = "Fe3GeTe2"

    # Compositional Guess: browse the experimental pattern against every
    # cached structure whose composition reduces to the same formula as
    # a user-typed guess (e.g. "Cu2O2" also matches structures stored as
    # "CuO"). This is purely a browsing/eyeball comparison feature -- it
    # does NOT feed into scoring, the bulk cache search, or the exact
    # target_composition report above. Those stay completely separate.
    compositional_guess_enabled: bool = False
    compositional_guess_composition: str = ""

    # Element exclusion filter. Comma/whitespace-separated element
    # symbols (any case, "Cu1"-style counts tolerated and ignored);
    # normalized to canonical Hill-friendly symbols by
    # pxrd_elements.parse_excluded_elements before use. Any cached
    # structure whose composition contains one of these elements is
    # dropped from the bulk cache search *before* scoring. Does not
    # affect the separate known-target-composition lookup/report --
    # that always scores exactly the composition the user typed.
    excluded_elements: str = ", ".join(DEFAULT_EXCLUDED_ELEMENTS)

    # File paths
    cache_file: Path = Path("/project/tyson/aad94/smallCukaCache.npz")
    composition_file: Path = Path("/project/tyson/aad94/cif_composition_list.csv")
    mmap_dir: Optional[Path] = None  # derived from cache_file if left None

    # Parallelism / performance
    nproc: int = min(
        int(os.environ.get("SLURM_CPUS_PER_TASK", cpu_count())), cpu_count()
    )
    ranges_per_process: int = 4
    extraction_buffer_size: int = 16 * 1024 * 1024
    rebuild_mmap_cache: bool = False

    # Experimental-pattern perturbation experiments
    perturbation_enabled: bool = False
    perturbation_range: float = 0.30
    perturbation_count: int = 7

    def guard_params(self) -> np.ndarray:
        """Packed subclass-guard parameters passed to the numba kernels:
        [max_share, extra_peak_penalty, extra_peak_min_intensity,
        shared_peak_credit]."""
        return np.asarray(
            [
                self.subclass_max_share,
                self.extra_peak_penalty,
                self.extra_peak_min_intensity,
                self.shared_peak_credit,
            ],
            dtype=np.float64,
        )

    def resolved_mmap_dir(self) -> Path:
        if self.mmap_dir is not None:
            return Path(self.mmap_dir)
        return Path(str(self.cache_file) + "_mmap")