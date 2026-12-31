"""
pxrd_backend/config/settings.py
============================================================
MatchConfig: every setting that used to be a hard-coded module
constant in the three original scripts. Same defaults, editable
live from the GUI's Settings tab.
============================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

from pxrd_backend.chemistry.elements import DEFAULT_EXCLUDED_ELEMENTS, parse_excluded_elements
from pxrd_backend.config.paths import resolve_project_path
from pxrd_backend.config.platform import available_cpu_count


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

    # Subclass guards (see pxrd_backend.matching.scoring.score_subclass).
    # These protect against skewed samples being matched by structures that
    # simply have a huge number of peaks inside the same subclass(es).
    subclass_max_share: float = 0.35  # strict cap on weight; sparse strata may leave unused budget
    extra_peak_penalty: float = 0.50  # weight of unexplained-simulated-peak penalty
    extra_peak_min_intensity: float = 0.10  # threshold ceiling (lowered to weakest observed peak)
    shared_peak_credit: float = 0.0  # 0 = unique simulated-peak ownership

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
    # pxrd_backend.chemistry.elements.parse_excluded_elements before use. Any cached
    # structure whose composition contains one of these elements is
    # dropped from the bulk cache search *before* scoring. Does not
    # affect the separate known-target-composition search/report --
    # that always scores exactly the composition the user typed.
    excluded_elements: str = ", ".join(DEFAULT_EXCLUDED_ELEMENTS)
    # Every required element must be present; additional elements are allowed.
    included_elements: str = ""

    # File paths
    cache_file: Path = Path("data/CompositionCukaCache.npz")
    mmap_dir: Optional[Path] = None  # derived from cache_file if left None

    # Parallelism / performance
    nproc: int = field(default_factory=available_cpu_count)
    ranges_per_process: int = 4
    extraction_buffer_size: int = 16 * 1024 * 1024
    rebuild_mmap_cache: bool = False

    # Experimental-pattern perturbation experiments
    perturbation_enabled: bool = False
    perturbation_range: float = 0.30
    perturbation_count: int = 7
    perturbation_mode: str = "range"  # "range" or "single"
    perturbation_shift: float = 0.0  # signed degrees in 2theta

    def __post_init__(self) -> None:
        self.cache_file = resolve_project_path(self.cache_file)
        if self.mmap_dir is not None:
            self.mmap_dir = resolve_project_path(self.mmap_dir)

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
            return resolve_project_path(self.mmap_dir)
        return Path(str(resolve_project_path(self.cache_file)) + "_mmap")


def validate_config(cfg: MatchConfig) -> None:
    overlap = parse_excluded_elements(cfg.included_elements) & parse_excluded_elements(cfg.excluded_elements)
    if overlap:
        raise ValueError("Elements cannot be both required and excluded: " + ", ".join(sorted(overlap)))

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

    if cfg.perturbation_mode not in {"range", "single"}:
        raise ValueError("Perturbation mode must be range or single.")

    if cfg.perturbation_mode == "range":
        if not np.isfinite(cfg.perturbation_range) or cfg.perturbation_range < 0:
            raise ValueError("Maximum 2theta shift must be finite and zero or greater.")
        if cfg.perturbation_count < 1:
            raise ValueError("Number of perturbation runs must be at least 1.")
    elif not np.isfinite(cfg.perturbation_shift):
        raise ValueError("Single 2theta shift must be finite.")

    if not (0.0 < cfg.subclass_max_share <= 1.0):
        raise ValueError("Max share per subclass must be in (0, 1].")

    if cfg.extra_peak_penalty < 0:
        raise ValueError("Unexplained-peak penalty must be zero or greater.")

    if not (0.0 <= cfg.extra_peak_min_intensity <= 1.0):
        raise ValueError("Min sim intensity must be between 0 and 1.")

    if not (0.0 <= cfg.shared_peak_credit <= 1.0):
        raise ValueError("Shared peak credit must be between 0 and 1.")

    if cfg.compositional_guess_enabled and not cfg.compositional_guess_composition:
        raise ValueError(
            "Compositional Guess is enabled but no composition was entered."
        )



def perturbation_shifts(cfg: MatchConfig) -> np.ndarray:
    if not cfg.perturbation_enabled:
        return np.asarray([0.0], dtype=np.float64)

    if cfg.perturbation_mode == "single":
        return np.asarray([cfg.perturbation_shift], dtype=np.float64)

    if cfg.perturbation_count == 1:
        # One requested run means the unshifted experimental pattern.
        return np.asarray([0.0], dtype=np.float64)

    return np.linspace(
        -abs(float(cfg.perturbation_range)),
        abs(float(cfg.perturbation_range)),
        int(cfg.perturbation_count),
        dtype=np.float64,
    )

