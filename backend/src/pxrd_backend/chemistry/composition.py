"""
pxrd_backend/chemistry/composition.py
============================================================
COMPOSITION LOOKUP
============================================================
"""

from __future__ import annotations

import csv
from functools import reduce as _functools_reduce
from math import gcd
from pathlib import Path

import numpy as np

from pxrd_backend.chemistry.elements import (
    composition_has_excluded_element,
    normalize_formula_to_hill,
    parse_composition_to_counts,
    to_hill_formula,
)

# The cif->poscar conversion prefixes cached structure names with one
# of these keys + "_" (e.g. "AlexConvHull_<name>"). The composition
# CSV's filename column was never given this prefix. Sorted longest
# first so a key that is itself a prefix of another key (AFLOW is a
# prefix of AFLOW_ICSD) is never matched too early.
CONVERSION_KEY_PREFIXES = sorted(
    [
        "AlexConvHull",
        "Alex1D",
        "Alex2D",
        "Alex3D",
        "MC3D",
        "COD",
        "MC2D",
        "MP",
        "RRUFF",
        "AFLOW_ICSD",
        "AFLOW",
        "OQMD",
        # The CIF->POSCAR converter's resolve_mp_key() fans "MP" out into
        # three sub-keys ("MP_mp_1234.vasp", "MP_mv_5678.vasp",
        # "MP_unknown_....vasp") instead of a flat "MP_" prefix. These
        # must come before the bare "MP" entry above (they do, since the
        # list is sorted longest-first) or stripping "MP_" alone leaves a
        # dangling "mp_"/"mv_"/"unknown_" that never matches the CSV.
        "MP_mp",
        "MP_mv",
        "MP_unknown",
        "MP_other",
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
    name = name.replace("\\", "/").rsplit("/", 1)[-1]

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
            return normalized_name[len(prefix) :]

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

    keys: list[str] = []

    def add(value: str) -> None:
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
        oqmd_id = normalized[len("OQMD_structure_") :]

        add(f"OQMD_{oqmd_id}")
        add(f"structure_{oqmd_id}")
        add(oqmd_id)

    # --------------------------------------------------------
    # Also handle the possibility that the input is already:
    #
    # OQMD_7928078
    # --------------------------------------------------------
    elif normalized.startswith("OQMD_"):
        oqmd_id = normalized[len("OQMD_") :]

        add(f"OQMD_structure_{oqmd_id}")

        if oqmd_id.startswith("structure_"):
            add(oqmd_id[len("structure_") :])

    return keys


def load_composition_lookup(composition_file: Path | None, log, cancel_check=None, progress=None) -> dict[str, str]:
    if not composition_file or not Path(composition_file).exists():
        log(f"Composition file not found (skipping compositions): {composition_file}")
        return {}

    lookup: dict[str, str] = {}
    file_bytes = Path(composition_file).stat().st_size
    log(f"Loading composition CSV: {composition_file} ({file_bytes / 1024**3:,.2f} GiB)")
    if progress:
        progress(0, file_bytes, "bytes", "Reading CSV")

    with open(
        composition_file, "r", encoding="utf-8", errors="replace", newline=""
    ) as f:
        reader = csv.DictReader(f)

        available = set(reader.fieldnames or [])

        filename_column = next(
            (c for c in FILENAME_COLUMN_CANDIDATES if c in available), None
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

        rows_read = 0
        for index, row in enumerate(reader):
            rows_read = index + 1
            if cancel_check is not None and index % 512 == 0:
                cancel_check()
            if progress and index % 8192 == 0:
                # The binary buffer's position counts bytes read (with small
                # read-ahead), even while TextIOWrapper's CSV iterator is active.
                progress(min(f.buffer.tell(), file_bytes), file_bytes, "bytes",
                         f"{index:,} rows processed · {len(lookup):,} lookup keys")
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

    if progress:
        progress(file_bytes, file_bytes, "bytes",
                 f"{rows_read:,} rows processed · {len(lookup):,} lookup keys")
    log(f"Loaded {len(lookup):,} filename/alias -> composition mappings.")

    return lookup


def get_composition(cached_name: str, composition_lookup: dict[str, str]) -> str:
    # Generate every reasonable representation of the identifier.
    keys = generate_lookup_keys(cached_name)

    for key in keys:
        composition = composition_lookup.get(key)

        if composition is not None:
            return composition

    return "N/A"


def find_structures_by_composition(
    names, composition_lookup, target_composition, cancel_check=None, progress=None
) -> list[int]:
    """
    Find every cached structure whose composition matches
    `target_composition`, comparing in Hill notation so case and
    subscript style ("Cu1" vs "Cu", "fe3gete2" vs "Fe3GeTe2") don't
    cause a real match to be missed.

    NOTE: this is an EXACT match (used by the "I know the material's
    identity" target-composition feature) -- it does not reduce by
    stoichiometric ratio, so "Fe2O3" and "Fe4O6" are treated as
    different here. For ratio-collapsing comparisons (e.g. treating
    "Cu2O2" and "CuO" as the same bucket), see
    find_structures_by_reduced_composition below.
    """
    target_normalized = normalize_formula_to_hill(target_composition)
    if not target_normalized:
        return []

    matches = []

    for index in range(names.size):
        if progress and index % 8192 == 0:
            progress(index, names.size, "structures")
        if cancel_check is not None and index % 512 == 0:
            cancel_check()
        full_name = str(names[index]).strip()

        composition = get_composition(full_name, composition_lookup)

        if composition == "N/A":
            continue

        if normalize_formula_to_hill(composition) == target_normalized:
            matches.append(index)

    if progress:
        progress(names.size, names.size, "structures")
    return matches


# ============================================================
# COMPOSITIONAL GUESS
#
# Support for the "Compositional Guess" GUI feature: given a formula
# the user thinks the unknown material might be, find every cached
# structure whose composition reduces (by GCD of the integer atom
# counts) to that same formula, so that e.g. a guess of "FeO2" also
# surfaces cache entries stored as "Fe2O4", "Fe4O8", etc. This is
# purely a comparison/browsing aid -- it never feeds into scoring or
# the bulk cache search, and is intentionally separate from the exact
# find_structures_by_composition used by the known-target feature.
# ============================================================


def reduce_formula(formula: str) -> str:
    """
    Reduce a formula to its simplest integer ratio.

    Examples:
        Cu2O2 -> CuO
        Fe4O6 -> Fe2O3
        Fe3GeTe2 -> Fe3GeTe2 (already reduced)

    Parsing goes through pxrd_backend.chemistry.elements.parse_composition_to_counts --
    the same case-insensitive, validated-against-KNOWN_ELEMENTS parser
    used everywhere else in the app -- rather than a separate ad hoc
    regex, so a lowercase or mixed-case guess ("cu2o2", "FE2o3")
    resolves exactly the same way a target-composition or exclusion-
    field entry would. Output is re-emitted via
    pxrd_backend.chemistry.elements.to_hill_formula for the same reason.

    Formulas with non-integer counts (rare, but not impossible in a
    messy CSV) are returned with counts unchanged rather than raising,
    since GCD reduction isn't defined for them.

    Returns the original (unparsed) string unchanged if nothing
    recognizable was found -- callers should treat that as "no
    formula" rather than a valid reduced key; reduced_hill_key below
    re-normalizes through normalize_formula_to_hill to guarantee that.
    """
    counts = parse_composition_to_counts(formula)

    if not counts:
        return formula

    if all(float(c).is_integer() for c in counts.values()):
        int_counts = [int(round(c)) for c in counts.values()]
        divisor = _functools_reduce(gcd, int_counts)

        if divisor > 1:
            counts = {element: c / divisor for element, c in counts.items()}

    return to_hill_formula(counts)


def reduced_hill_key(formula: str) -> str:
    """
    Canonical bucket key for the Compositional Guess feature: reduce
    to lowest integer ratio, then Hill-format, so "Cu2O2", "CuO", and
    "Cu1O1" all collapse to the same key ("CuO"). Case-insensitive,
    since reduce_formula above parses through
    pxrd_backend.chemistry.elements.parse_composition_to_counts.
    """
    return normalize_formula_to_hill(reduce_formula(formula))


def find_structures_by_reduced_composition(
    names,
    composition_lookup: dict[str, str],
    guess_composition: str,
    cancel_check=None,
    progress=None,
) -> list[int]:
    """
    Compositional Guess bucket: every cached structure whose
    composition reduces (by GCD) to the same formula as
    `guess_composition`. Structures with an unresolved ("N/A")
    composition are skipped, same as find_structures_by_composition.
    """
    target_key = reduced_hill_key(guess_composition)
    if not target_key:
        return []

    matches = []

    for index in range(names.size):
        if progress and index % 8192 == 0:
            progress(index, names.size, "structures")
        if cancel_check is not None and index % 512 == 0:
            cancel_check()
        full_name = str(names[index]).strip()

        composition = get_composition(full_name, composition_lookup)

        if composition == "N/A":
            continue

        if reduced_hill_key(composition) == target_key:
            matches.append(index)

    if progress:
        progress(names.size, names.size, "structures")
    return matches


def build_structure_composition_index(
    names,
    composition_lookup: dict[str, str],
    cancel_check=None,
    progress=None,
) -> list[str]:
    """
    Resolve every cached structure's composition once, in cache
    order. Shared groundwork for the element-exclusion filter so
    composition lookup only happens once per run rather than once
    per filter check.
    """
    resolved = []
    for index, name in enumerate(names):
        if progress and index % 8192 == 0:
            progress(index, names.size, "structures")
        if cancel_check is not None and index % 512 == 0:
            cancel_check()
        resolved.append(get_composition(str(name).strip(), composition_lookup))
    if progress:
        progress(names.size, names.size, "structures")
    return resolved


def filter_excluded_structures(
    compositions: list[str],
    excluded_elements: set[str],
    cancel_check=None,
    progress=None,
) -> np.ndarray:
    """
    Return the int64 array of structure indices (positions into
    `compositions`, i.e. cache order) whose composition does NOT
    contain any element in `excluded_elements`.

    Structures with an unresolved ("N/A") composition are always
    kept -- see composition_has_excluded_element. If
    `excluded_elements` is empty, every index is returned unchanged.
    """
    if not excluded_elements:
        return np.arange(len(compositions), dtype=np.int64)

    kept = []
    for index, composition in enumerate(compositions):
        if progress and index % 8192 == 0:
            progress(index, len(compositions), "structures")
        if cancel_check is not None and index % 512 == 0:
            cancel_check()
        if not composition_has_excluded_element(composition, excluded_elements):
            kept.append(index)
    if progress:
        progress(len(compositions), len(compositions), "structures")
    return np.asarray(kept, dtype=np.int64)
