"""
pxrd_backend/data/cache.py
============================================================
CACHE MMAP EXTRACTION / VALIDATION  (parameterized on cfg instead
of module-level constants, logic otherwise unchanged from the
matching script)
============================================================
"""

from __future__ import annotations

import os
import json
import shutil
import zipfile
from pathlib import Path
from typing import Optional

import numpy as np

from pxrd_backend.config.settings import MatchConfig
from pxrd_backend.chemistry.composition import COMPOSITION_MEMBERS, PackedCompositions


def mmap_paths(mmap_dir: Path) -> dict[str, Path]:
    return {
        "flat_d": mmap_dir / "flat_d.npy",
        "flat_i": mmap_dir / "flat_i.npy",
        "offsets": mmap_dir / "offsets.npy",
        "names": mmap_dir / "names.npy",
        "wavelength": mmap_dir / "wavelength.npy",
        **{name: mmap_dir / (name + ".npy") for name in COMPOSITION_MEMBERS},
    }


def mmap_cache_is_valid(mmap_dir: Path, wavelength: float, cache_file: Path | None = None) -> bool:
    paths = mmap_paths(mmap_dir)
    if not mmap_dir.is_dir():
        return False
    for p in paths.values():
        if not p.is_file():
            return False
    try:
        if cache_file is not None:
            if json.loads((mmap_dir / "source.json").read_text(encoding="utf-8")) != _source_identity(cache_file):
                return False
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
        if valid:
            PackedCompositions.open(mmap_dir, names.size)
        del flat_d, flat_i, offsets, names, wl
        return bool(valid)
    except Exception:
        return False


def _source_identity(cache_file: Path) -> dict:
    info = cache_file.stat()
    return {"path": str(cache_file.resolve()), "size": info.st_size, "mtime_ns": info.st_mtime_ns}


def extract_cache_members_streaming(cfg: MatchConfig, log, cancel_check=None, progress=None) -> None:
    check = cancel_check or (lambda: None)
    check()
    cache_file = Path(cfg.cache_file)
    mmap_dir = cfg.resolved_mmap_dir()
    if not cache_file.exists():
        raise FileNotFoundError(f"Cache file not found: {cache_file}")
    source_identity = _source_identity(cache_file)
    if not cfg.rebuild_mmap_cache and mmap_cache_is_valid(mmap_dir, cfg.wavelength, cache_file):
        log(f"Using existing memory-mapped cache: {mmap_dir}")
        return

    temporary_dir = Path(str(mmap_dir) + f".building_{os.getpid()}")
    if temporary_dir.exists():
        shutil.rmtree(temporary_dir, ignore_errors=True)
    temporary_dir.mkdir(parents=True, exist_ok=False)

    required_members = {path.name for path in mmap_paths(mmap_dir).values()}
    log("Extracting cache arrays with bounded streaming I/O...")

    try:
        with zipfile.ZipFile(cache_file, mode="r") as archive:
            available = set(archive.namelist())
            missing = required_members - available
            if missing & {name + ".npy" for name in COMPOSITION_MEMBERS}:
                raise ValueError("The selected PXRD cache lacks embedded composition metadata. "
                                 "Select CompositionCukaCache.npz (composition schema v1) built with the new cache builder.")
            if missing:
                raise KeyError("Cache is missing required members: " + ", ".join(sorted(missing)))
            total_bytes = sum(archive.getinfo(member).file_size for member in required_members)
            written = 0
            if progress:
                progress(0, total_bytes, "bytes", "Extracting memory-mapped arrays")
            for member_name in sorted(required_members):
                check()
                destination = temporary_dir / member_name
                member_info = archive.getinfo(member_name)
                log(f"  Extracting {member_name}: {member_info.file_size / (1024 ** 3):,.2f} GiB")
                with archive.open(member_info, mode="r") as source:
                    with open(destination, mode="wb", buffering=0) as output:
                        while True:
                            check()
                            block = source.read(cfg.extraction_buffer_size)
                            if not block:
                                break
                            output.write(block)
                            written += len(block)
                            if progress:
                                progress(written, total_bytes, "bytes", member_name)

        # Validate before publishing so a malformed cache cannot replace a valid one.
        check()
        if _source_identity(cache_file) != source_identity:
            raise RuntimeError("The selected cache changed during extraction; retry.")
        if not mmap_cache_is_valid(temporary_dir, cfg.wavelength):
            raise RuntimeError("Extracted memory-mapped cache failed validation (including composition metadata).")
        (temporary_dir / "source.json").write_text(json.dumps(source_identity), encoding="utf-8")
        # Publish only a complete extraction; cancellation leaves the previous cache intact.
        check()
        if mmap_dir.exists():
            shutil.rmtree(mmap_dir, ignore_errors=True)
        os.replace(temporary_dir, mmap_dir)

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


def make_peak_balanced_ranges(
    offsets: np.ndarray,
    requested_ranges: int,
    indices: Optional[np.ndarray] = None,
) -> list[tuple[int, int]]:
    """
    Partition structures into `requested_ranges` chunks balanced by
    cumulative peak count.

    If `indices` is None (default, unchanged from before), every
    structure 0..offsets.size-2 is partitioned directly and the
    returned tuples are raw structure-index ranges.

    If `indices` is given (an int64 array of structure indices --
    e.g. the survivors of an element-exclusion filter), only that
    subset is partitioned, balanced by *those* structures' peak
    counts, and the returned tuples are (start_position, end_position)
    into `indices` itself -- i.e. `indices[start_position:end_position]`
    is the actual set of structure indices in that chunk. Callers that
    pass `indices` must also hand `indices` to whatever consumes these
    ranges (see pxrd_backend.matching.scoring.initialize_worker's `indices` argument).
    """
    if indices is not None:
        number_of_structures = int(indices.size)
        if number_of_structures <= 0:
            return []

        requested_ranges = max(1, min(requested_ranges, number_of_structures))
        peak_counts = offsets[indices + 1] - offsets[indices]
        cumulative_peaks = np.concatenate(([0], np.cumsum(peak_counts)))
        total_peaks = int(cumulative_peaks[-1])

        if total_peaks <= 0:
            chunk_size = (number_of_structures + requested_ranges - 1) // requested_ranges
            return [
                (s, min(s + chunk_size, number_of_structures))
                for s in range(0, number_of_structures, chunk_size)
            ]

        boundaries = [0]
        for part in range(1, requested_ranges):
            target_peak = (total_peaks * part) // requested_ranges
            boundary = int(np.searchsorted(cumulative_peaks, target_peak, side="left"))
            boundary = max(boundary, boundaries[-1] + 1)
            boundary = min(boundary, number_of_structures)
            if boundary > boundaries[-1]:
                boundaries.append(boundary)
        if boundaries[-1] != number_of_structures:
            boundaries.append(number_of_structures)

        return [
            (boundaries[i], boundaries[i + 1])
            for i in range(len(boundaries) - 1)
            if boundaries[i + 1] > boundaries[i]
        ]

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
