"""Chemistry from schema-v1 packed, structure-aligned PXRD cache metadata.

No filename joins or materialized per-structure formula strings are needed.
Formula ID zero means unknown; a full Hill formula is stored exactly once.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import reduce
from math import gcd
from pathlib import Path
import sys

import numpy as np
from numba import njit

from pxrd_backend.chemistry.elements import (
    normalize_formula_to_hill, parse_composition_to_counts, to_hill_formula,
)

COMPOSITION_MEMBERS = (
    "composition_ids", "composition_offsets", "composition_utf8",
    "composition_schema_version",
)
FORMULA_CHUNK = 65_536
STRUCTURE_CHUNK = 250_000


def get_id(name: str) -> str:
    name = str(name).strip()
    return name[:-5] if name.lower().endswith(".vasp") else name


def reduce_formula(formula: str) -> str:
    counts = parse_composition_to_counts(formula)
    if not counts:
        return ""
    if all(float(c).is_integer() for c in counts.values()):
        divisor = reduce(gcd, (int(c) for c in counts.values()))
        if divisor > 1:
            counts = {e: c / divisor for e, c in counts.items()}
    return to_hill_formula(counts)


def reduced_hill_key(formula: str) -> str:
    return reduce_formula(formula)


def _symbol_mask(elements):
    mask = np.zeros(26 * 27, dtype=np.bool_)
    for symbol in elements:
        code = (ord(symbol[0]) - 65) * 27
        if len(symbol) == 2:
            code += ord(symbol[1]) - 96
        mask[code] = True
    return mask


@njit(cache=not getattr(sys, "frozen", False))
def _scan_formula_symbols(offsets, data, first, last, symbols, exact_count, out):
    """Scan packed ASCII tokens once per unique formula, in native code."""
    for fid in range(first, last):
        i = int(offsets[fid])
        end = int(offsets[fid + 1])
        count = 0
        all_match = True
        any_match = False
        while i < end:
            c = int(data[i])
            if 65 <= c <= 90:
                code = (c - 65) * 27
                count += 1
                if i + 1 < end and 97 <= int(data[i + 1]) <= 122:
                    code += int(data[i + 1]) - 96
                    i += 1
                if symbols[code]:
                    any_match = True
                else:
                    all_match = False
            i += 1
        if exact_count >= 0:
            out[fid] = all_match and count == exact_count
        else:
            out[fid] = any_match


@njit(cache=not getattr(sys, "frozen", False))
def _scan_element_filters(offsets, data, first, last, required, forbidden, required_count, out):
    """One native scan per unique canonical formula, then map structure IDs."""
    for fid in range(first, last):
        i = int(offsets[fid])
        end = int(offsets[fid + 1])
        found = 0
        allowed = True
        while i < end:
            c = int(data[i])
            if 65 <= c <= 90:
                code = (c - 65) * 27
                if i + 1 < end and 97 <= int(data[i + 1]) <= 122:
                    code += int(data[i + 1]) - 96
                    i += 1
                if forbidden[code]:
                    allowed = False
                    break
                if required[code]:
                    found += 1
            i += 1
        out[fid] = allowed and found == required_count


@njit(cache=not getattr(sys, "frozen", False))
def _scan_exact_formula(offsets, data, first, last, target, out):
    for fid in range(first, last):
        start = int(offsets[fid])
        if int(offsets[fid + 1]) - start != len(target):
            continue
        match = True
        for j in range(len(target)):
            if data[start + j] != target[j]:
                match = False
                break
        out[fid] = match


@dataclass(frozen=True)
class PackedCompositions:
    """Read-only memory maps, with ID 0 reserved for an unknown formula."""
    ids: np.ndarray
    offsets: np.ndarray
    utf8: np.ndarray

    @classmethod
    def open(cls, directory: Path, structure_count: int, cancel_check=None):
        arrays = {name: np.load(directory / (name + ".npy"), mmap_mode="r",
                                allow_pickle=False) for name in COMPOSITION_MEMBERS}
        version = arrays["composition_schema_version"]
        if version.shape != (1,) or version.dtype.kind != "u" or int(version[0]) != 1:
            raise ValueError("Unsupported composition cache schema; expected version 1.")
        ids = arrays["composition_ids"]
        offsets = arrays["composition_offsets"]
        utf8 = arrays["composition_utf8"]
        if ids.shape != (structure_count,) or ids.dtype.kind != "u" or ids.dtype.itemsize not in (1, 2, 4):
            raise ValueError("Invalid composition IDs: expected one unsigned ID per structure.")
        if offsets.ndim != 1 or offsets.dtype.kind != "u" or offsets.dtype.itemsize not in (4, 8) or len(offsets) < 2:
            raise ValueError("Invalid composition offsets.")
        if utf8.ndim != 1 or utf8.dtype != np.uint8:
            raise ValueError("Invalid packed composition bytes.")
        if int(offsets[0]) != 0 or int(offsets[1]) != 0 or int(offsets[-1]) != len(utf8):
            raise ValueError("Invalid composition offsets or missing unknown-formula sentinel.")
        check = cancel_check or (lambda: None)
        for start in range(1, len(offsets) - 1, STRUCTURE_CHUNK):
            check()
            stop = min(start + STRUCTURE_CHUNK, len(offsets) - 1)
            if np.any(offsets[start + 1:stop + 1] <= offsets[start:stop]):
                raise ValueError("Composition offsets must increase for each known formula.")
        for start in range(0, len(ids), STRUCTURE_CHUNK):
            check()
            if int(ids[start:start + STRUCTURE_CHUNK].max()) >= len(offsets) - 1:
                raise ValueError("Composition ID outside formula dictionary.")
        return cls(ids, offsets, utf8)

    @property
    def formula_count(self):
        return len(self.offsets) - 1  # includes sentinel ID zero

    def formula(self, formula_id: int) -> str:
        if formula_id == 0:
            return "N/A"
        start, end = self.offsets[formula_id:formula_id + 2]
        return self.utf8[int(start):int(end)].tobytes().decode("utf-8")

    def for_structure(self, index: int) -> str:
        return self.formula(int(self.ids[index]))

    def coverage(self, cancel_check=None):
        check = cancel_check or (lambda: None)
        known = 0
        for start in range(0, len(self.ids), STRUCTURE_CHUNK):
            check()
            known += int(np.count_nonzero(self.ids[start:start + STRUCTURE_CHUNK]))
        return known

    def _formula_mask(self, scanner, *args, cancel_check=None, progress=None):
        check = cancel_check or (lambda: None)
        mask = np.zeros(self.formula_count, dtype=np.bool_)
        total = self.formula_count - 1
        for start in range(1, self.formula_count, FORMULA_CHUNK):
            check()
            stop = min(start + FORMULA_CHUNK, self.formula_count)
            scanner(self.offsets, self.utf8, start, stop, *args, mask)
            if progress:
                progress(stop - 1, total, "formulas", "Scanning unique full formulas")
        return mask

    def _structure_indices(self, mask, cancel_check=None, progress=None):
        check = cancel_check or (lambda: None)
        parts = []
        total = len(self.ids)
        for start in range(0, total, STRUCTURE_CHUNK):
            check()
            stop = min(start + STRUCTURE_CHUNK, total)
            parts.append(np.flatnonzero(mask[self.ids[start:stop]]) + start)
            if progress:
                progress(stop, total, "structures", "Applying composition IDs")
        return np.concatenate(parts).astype(np.int64, copy=False) if parts else np.empty(0, dtype=np.int64)

    def filter_excluded(self, excluded_elements, cancel_check=None, progress=None):
        if not excluded_elements:
            return np.arange(len(self.ids), dtype=np.int64)
        excluded = self._formula_mask(_scan_formula_symbols, _symbol_mask(excluded_elements), -1,
                                      cancel_check=cancel_check, progress=progress)
        # Unknown composition cannot establish presence of an excluded element.
        return self._structure_indices(~excluded, cancel_check, progress)

    def filter_elements(self, required_elements, excluded_elements, cancel_check=None, progress=None):
        if not required_elements:
            return self.filter_excluded(excluded_elements, cancel_check, progress)
        if set(required_elements) & set(excluded_elements):
            raise ValueError("Required and excluded elements overlap.")
        mask = self._formula_mask(
            _scan_element_filters, _symbol_mask(required_elements), _symbol_mask(excluded_elements),
            len(required_elements), cancel_check=cancel_check, progress=progress,
        )
        # Unknown formula (ID 0) cannot establish presence of required elements.
        return self._structure_indices(mask, cancel_check, progress)

    def find_exact(self, target, cancel_check=None, progress=None):
        normalized = normalize_formula_to_hill(target)
        if not normalized:
            return np.empty(0, dtype=np.int64)
        encoded = np.frombuffer(normalized.encode("ascii"), dtype=np.uint8)
        mask = self._formula_mask(_scan_exact_formula, encoded, cancel_check=cancel_check, progress=progress)
        return self._structure_indices(mask, cancel_check, progress)

    def find_reduced(self, target, cancel_check=None, progress=None):
        key = reduced_hill_key(target)
        if not key:
            return np.empty(0, dtype=np.int64)
        elements = set(parse_composition_to_counts(key))
        # Native element-set prefilter; only chemically compatible distinct
        # formulas need Python stoichiometric reduction.
        possible = self._formula_mask(_scan_formula_symbols, _symbol_mask(elements), len(elements),
                                      cancel_check=cancel_check, progress=progress)
        candidates = np.flatnonzero(possible)
        check = cancel_check or (lambda: None)
        mask = np.zeros(self.formula_count, dtype=np.bool_)
        for i, fid in enumerate(candidates):
            if i % 1024 == 0:
                check()
                if progress:
                    progress(i, len(candidates), "formulas", "Comparing reduced stoichiometry")
            mask[fid] = reduced_hill_key(self.formula(int(fid))) == key
        if progress:
            progress(len(candidates), len(candidates), "formulas", "Comparing reduced stoichiometry")
        return self._structure_indices(mask, cancel_check, progress)
