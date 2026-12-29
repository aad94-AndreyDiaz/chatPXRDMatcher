"""
pxrd_backend/data/experimental.py
============================================================
EXPERIMENTAL PATTERN PARSING + NORMALIZATION
Folds in pxrd_normalize.py's tolerant line parser (handles .dat/.xy
files with headers/comments interspersed) and the matcher's
pair-token parser (handles the "name,2theta1 int1,2theta2 int2,..."
CSV format), so basically anything you hand it will parse.
============================================================
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path
from typing import Optional

import numpy as np

# CSV field limit (same rationale as the original scripts: some
# experimental/cache rows are very long single fields)
_max_int = sys.maxsize
while True:
    try:
        csv.field_size_limit(_max_int)
        break
    except OverflowError:
        _max_int //= 10

_NUMBER = r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
_NUMBER_RE = re.compile(_NUMBER)
_DATA_LINE_RE = re.compile(r"^[\d\.\s,eE+\-]+$")


def fast_pair(value) -> Optional[tuple[float, float]]:
    text = str(value).strip().replace(",", " ").replace("(", " ").replace(")", " ")
    parts = text.split()
    if len(parts) < 2:
        return None
    try:
        return float(parts[0]), float(parts[1])
    except (TypeError, ValueError):
        return None


def _numbers_from_pure_numeric_lines(text: str) -> list[float]:
    """Strategy A: strip out any line containing letters (headers,
    comments, metadata), then pull every number out of what's left in
    reading order. Handles one-pair-per-line .dat/.xy files as well as
    plain two-column '2theta,intensity' or '2theta intensity' CSVs."""
    data_lines = [ln.strip() for ln in text.splitlines() if ln.strip() and _DATA_LINE_RE.match(ln.strip())]
    blob = " ".join(data_lines)
    return [float(m.group(0)) for m in _NUMBER_RE.finditer(blob)]


def _pairs_from_token_format(text: str) -> tuple[list[float], list[float]]:
    """Strategy B: the matcher / pxrd_normalize.py format --
    comma-separated 'theta intensity' tokens, optionally preceded by a
    non-numeric name/id field. Non-pair tokens (like a leading name)
    are simply skipped."""
    theta_values, intensity_values = [], []
    for row in csv.reader(text.splitlines()):
        for item in row:
            pair = fast_pair(item)
            if pair is None:
                continue
            theta_values.append(pair[0])
            intensity_values.append(pair[1])
    return theta_values, intensity_values


def parse_experimental_file(path: Path) -> tuple[np.ndarray, np.ndarray]:
    if not path.exists():
        raise FileNotFoundError(f"Experimental file not found: {path}")

    text = path.read_text(errors="ignore")

    numbers = _numbers_from_pure_numeric_lines(text)
    if len(numbers) >= 4 and len(numbers) % 2 == 0:
        theta = np.asarray(numbers[0::2], dtype=np.float64)
        intensity = np.asarray(numbers[1::2], dtype=np.float64)
        if theta.size > 0:
            return theta, intensity

    theta_values, intensity_values = _pairs_from_token_format(text)
    if theta_values:
        return np.asarray(theta_values, dtype=np.float64), np.asarray(intensity_values, dtype=np.float64)

    raise ValueError(f"Could not find any 2theta/intensity pairs in: {path}")


def theta_to_d(theta: np.ndarray, wavelength: float) -> np.ndarray:
    theta = np.asarray(theta, dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        d = wavelength / (2.0 * np.sin(np.deg2rad(theta / 2.0)))
    return d.astype(np.float32)


def normalize_intensity(intensity: np.ndarray) -> np.ndarray:
    """sqrt(I / Imax) scaling -- the SAME normalization the cache was
    built with and the matcher scores against. Also reused for the
    display trace so the plotted experimental pattern is on the same
    footing as the plotted simulated pattern."""
    intensity = np.asarray(intensity, dtype=np.float32)
    if intensity.size == 0:
        return np.zeros(0, dtype=np.float32)
    intensity = np.where(np.isfinite(intensity), intensity, 0.0)
    intensity = np.clip(intensity, 0.0, None)
    maximum = float(np.max(intensity))
    if maximum <= 0:
        return np.zeros_like(intensity, dtype=np.float32)
    return np.sqrt(intensity / maximum).astype(np.float32)


def load_and_normalize_experimental(path: Path) -> dict:
    theta, intensity = parse_experimental_file(path)

    valid = np.isfinite(theta) & np.isfinite(intensity) & (theta > 0)
    theta, intensity = theta[valid], intensity[valid]
    if theta.size == 0:
        raise ValueError("No valid experimental peaks (theta > 0, finite) remain after parsing.")

    order = np.argsort(theta)
    theta = np.ascontiguousarray(theta[order], dtype=np.float32)
    raw_intensity = np.ascontiguousarray(intensity[order], dtype=np.float32)

    norm_intensity = normalize_intensity(raw_intensity)  # sqrt scale, used for scoring
    display_intensity = norm_intensity * 100.0  # 0-100 scale, used for plotting

    return {
        "theta": theta,
        "raw_intensity": raw_intensity,
        "norm_intensity": norm_intensity,
        "display_intensity": display_intensity,
    }


def compute_experimental_d_windows(exp_theta, two_theta_tolerance, wavelength):
    theta_hi_edge = exp_theta.astype(np.float64) + two_theta_tolerance
    theta_lo_edge = np.maximum(exp_theta.astype(np.float64) - two_theta_tolerance, 1e-4)
    exp_d = theta_to_d(exp_theta, wavelength)
    d_at_lo_edge = theta_to_d(theta_lo_edge, wavelength)
    d_at_hi_edge = theta_to_d(theta_hi_edge, wavelength)
    tol_minus = np.clip(exp_d.astype(np.float64) - d_at_hi_edge.astype(np.float64), 1e-6, None).astype(np.float32)
    tol_plus = np.clip(d_at_lo_edge.astype(np.float64) - exp_d.astype(np.float64), 1e-6, None).astype(np.float32)
    return exp_d, tol_minus, tol_plus
