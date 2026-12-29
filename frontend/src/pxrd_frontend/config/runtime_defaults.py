"""EDIT THIS FILE to change the desktop and browser application's initial runtime settings.

Each launch starts with these values. Users can still edit all exposed fields
in the application. An optional runtime_defaults.json beside the executable
or in the checkout root overrides individual values without rebuilding.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pxrd_backend.chemistry.elements import DEFAULT_EXCLUDED_ELEMENTS
from pxrd_backend.config.paths import project_root
from pxrd_backend.config.settings import MatchConfig, validate_config


# ----------------------- initial matching settings -----------------------
INITIAL_MATCH_SETTINGS = {
    # Data files: relative to the runtime root, or use absolute paths.
    # The filename in each setting is also used for automatic discovery.
    "cache_file": "data/smallCukaCache.npz",
    "composition_file": "data/cif_composition_list.csv",
    "mmap_dir": None,                     # None = beside the selected cache

    # CPU resources and memory-mapped cache
    "nproc": None,                        # None = auto (CPU affinity / quotas / SLURM)
    "ranges_per_process": 4,
    "extraction_buffer_size": 16 * 1024 * 1024,
    "rebuild_mmap_cache": False,

    # Instrument geometry and scoring
    "wavelength": 1.5418,
    "two_theta_tolerance": 0.15,
    "subclass_count": 5,
    "top_n": 60,
    "intensity_match_threshold": 0.25,
    "intensity_quality_near": 0.60,
    "intensity_quality_floor": 0.05,
    "intensity_quality_decay": 3.0,
    "missing_peak_penalty": 1.0,
    "subclass_max_share": 0.35,
    "extra_peak_penalty": 0.50,
    "extra_peak_min_intensity": 0.10,
    "shared_peak_credit": 0.50,

    # Composition filtering and reporting
    "excluded_elements": ", ".join(DEFAULT_EXCLUDED_ELEMENTS),
    "target_composition_known": False,
    "target_composition": "Fe3GeTe2",
    "compositional_guess_enabled": False,
    "compositional_guess_composition": "",

    # Experimental-pattern perturbation
    "perturbation_enabled": False,
    "perturbation_range": 0.30,
    "perturbation_count": 7,
}

# ----------------------- initial desktop display settings ----------------
INITIAL_DESKTOP_SETTINGS = {
    "experimental_file": "",
    "output_figure": "",
    "output_matchlist": "",
    "x_axis_mode": "2theta",             # "2theta" or "d"
    "y_axis_mode": "sqrt",               # "sqrt" or "intensity"
    "target_search": "",
    "downloads_search_days": 30,
}

OVERRIDE_FILENAME = "runtime_defaults.json"


@dataclass(frozen=True)
class RuntimeDefaults:
    match: MatchConfig
    desktop: dict[str, Any]
    warnings: tuple[str, ...] = ()


def _validate_override(key: str, value: Any, default: Any) -> None:
    """Reject malformed settings before they reach Tk or the backend."""
    if key == "nproc":
        if value is None or (type(value) is int and value > 0):
            return
        raise ValueError("nproc must be a positive integer or null (auto)")
    if key in {"mmap_dir", "composition_file"}:
        if value is None or isinstance(value, str):
            return
        raise ValueError(f"{key} must be a path string or null")
    if isinstance(default, bool):
        valid = type(value) is bool
    elif isinstance(default, int):
        valid = type(value) is int
    elif isinstance(default, float):
        valid = type(value) in (int, float)
    else:
        valid = isinstance(value, str)
    if not valid:
        raise ValueError(f"{key} has the wrong value type")
    if key == "cache_file" and not value.strip():
        raise ValueError("cache_file must not be blank")
    if key in {"downloads_search_days", "extraction_buffer_size"} and value < 1:
        raise ValueError(f"{key} must be positive")
    if key == "x_axis_mode" and value not in {"2theta", "d"}:
        raise ValueError("x_axis_mode must be 2theta or d")
    if key == "y_axis_mode" and value not in {"sqrt", "intensity"}:
        raise ValueError("y_axis_mode must be sqrt or intensity")


def _make_match(values: dict[str, Any]) -> MatchConfig:
    values = dict(values)
    if values["nproc"] is None:
        values.pop("nproc")              # independent backend's automatic CPU default
    for key in ("cache_file", "composition_file", "mmap_dir"):
        values[key] = Path(values[key]) if values[key] else None
    match = MatchConfig(**values)
    validate_config(match)
    return match


def load_runtime_defaults(override_path: Path | None = None) -> RuntimeDefaults:
    """Read optional JSON overrides; use source defaults if a file is invalid."""
    match = dict(INITIAL_MATCH_SETTINGS)
    desktop = dict(INITIAL_DESKTOP_SETTINGS)
    path = override_path if override_path is not None else project_root() / OVERRIDE_FILENAME
    try:
        if path.is_file():
            overrides = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(overrides, dict):
                raise ValueError("expected an object of settings")
            for key, value in overrides.items():
                if key in match:
                    _validate_override(key, value, match[key])
                    match[key] = value
                elif key in desktop:
                    _validate_override(key, value, desktop[key])
                    desktop[key] = value
                else:
                    raise ValueError(f"unknown setting: {key}")
        return RuntimeDefaults(_make_match(match), desktop)
    except (OSError, TypeError, ValueError) as exc:
        return RuntimeDefaults(
            _make_match(INITIAL_MATCH_SETTINGS),
            dict(INITIAL_DESKTOP_SETTINGS),
            (f"Could not load {path.name}: {exc}. Using built-in runtime defaults.",),
        )
