"""
pxrd_backend/chemistry/elements.py
============================================================
ELEMENT / COMPOSITION UTILITIES

Two related jobs live here:

  1. Hill-notation parsing & formatting for composition strings, so a
     user-typed target composition ("cu1", "CU", "Cu") always
     normalizes to the exact same canonical string ("Cu") that the
     rest of the app (packed composition cache) uses for comparison.

  2. Parsing a free-typed "elements to exclude" field into a set of
     canonical element symbols, plus the composition-vs-exclusion
     matching test used to filter the cache before scoring.

Nothing here touches Tk, numpy memmaps, or the numba scoring kernels
-- it's pure string/dict logic so it's cheap to unit test and safe to
import from pxrd_backend/config/settings.py without creating import cycles.
============================================================
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, localcontext
from typing import Iterable, Optional

# Canonical (proper-case) symbols for all 118 elements. Used to
# validate/canonicalize whatever case a user types -- "cu", "CU", and
# "Cu" all resolve to "Cu".
# fmt: off
KNOWN_ELEMENTS = [
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne",
    "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
    "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
    "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
    "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
    "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th",
    "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm",
    "Md", "No", "Lr", "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds",
    "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
]
# fmt: on

# Case-insensitive lookup: "cu" -> "Cu", "FE" -> "Fe", etc.
_CANONICAL_BY_LOWER = {symbol.lower(): symbol for symbol in KNOWN_ELEMENTS}

# "Textbook" default for the exclusion field: carbon is the classic
# PXRD interferent (amorphous carbon tape/coating used to mount a
# sample contributes a broad background hump, and adventitious carbon
# is present on almost every sample surface). This is only a starting
# point -- the Settings tab field is fully user-editable, and this
# list is intentionally short so it doesn't silently exclude common
# legitimate compositions (oxides, nitrides, etc.) by default.
DEFAULT_EXCLUDED_ELEMENTS = ["C"]


def canonicalize_element_symbol(token: str) -> Optional[str]:
    """
    Map a case-insensitive element token ("cu", "CU", "Cu") to its
    canonical symbol ("Cu"), or None if it isn't a recognized element.
    """
    token = token.strip()
    if not token:
        return None
    return _CANONICAL_BY_LOWER.get(token.lower())


_LETTER_RE = re.compile(r"[A-Za-z]")
_DIGIT_RE = re.compile(r"[0-9.]")


def parse_composition_to_counts(formula: str) -> dict[str, float]:
    """
    Parse a composition string into {canonical element symbol: count}.

    Properly-cased formulas are parsed strictly first (CO is C + O,
    Co is cobalt, CU is carbon + uranium). When that fails, the original
    case-insensitive parser accepts lower-case and mixed-case user input.
    An element with no trailing number is treated as count 1
    ("Cu" == "Cu1"). Unrecognized characters are skipped rather than
    raising, so a stray character in a hand-typed field can't crash a
    run -- callers that need strict validation should inspect the
    returned dict against their own expectations.
    """
    counts: dict[str, float] = {}
    if not formula:
        return counts

    text = re.sub(r"\s+", "", formula.strip())
    if formula.strip().upper() in {"N/A", "PARSE_ERROR", "UNKNOWN", "NONE", "NULL"}:
        return counts
    # Prefer chemically correct case for canonical Hill formulas. Otherwise
    # retain the existing case-insensitive input handling for user-entered text.
    strict = re.compile(r"([A-Z][a-z]?)([0-9]+(?:\.[0-9]*)?|\.[0-9]+)?")
    strict_counts = {}
    pos = 0
    while pos < len(text):
        match = strict.match(text, pos)
        if match is None or match[1] not in KNOWN_ELEMENTS:
            break
        symbol, amount = match.groups()
        strict_counts[symbol] = strict_counts.get(symbol, 0.0) + float(amount or "1")
        pos = match.end()
    if pos == len(text) and strict_counts:
        return strict_counts

    n = len(text)
    i = 0

    while i < n:
        if not _LETTER_RE.match(text[i]):
            i += 1
            continue

        symbol = None
        consumed = 0

        if i + 1 < n and _LETTER_RE.match(text[i + 1]):
            two_letter = canonicalize_element_symbol(text[i : i + 2])
            if two_letter is not None:
                symbol, consumed = two_letter, 2

        if symbol is None:
            one_letter = canonicalize_element_symbol(text[i])
            if one_letter is not None:
                symbol, consumed = one_letter, 1

        if symbol is None:
            i += 1
            continue

        i += consumed

        number_start = i
        while i < n and _DIGIT_RE.match(text[i]):
            i += 1
        count_text = text[number_start:i]

        count = float(count_text) if count_text else 1.0
        counts[symbol] = counts.get(symbol, 0.0) + count

    return counts


def _format_count(count: float) -> str:
    # Hill notation conventionally omits the subscript when count == 1,
    # which is exactly what makes "Cu1" and "Cu" render identically.
    if count == 1:
        return ""
    if count == int(count):
        return str(int(count))
    text = format(Decimal(str(count)), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def to_hill_formula(counts: dict[str, float]) -> str:
    """
    Format an {element: count} dict as a Hill-notation string: carbon
    first (if present), hydrogen second (only if carbon is present),
    then every other element alphabetically. With no carbon, every
    element -- including hydrogen -- is alphabetical.
    """
    elements = [element for element, count in counts.items() if count != 0]
    if not elements:
        return ""

    has_carbon = "C" in counts
    ordered: list[str] = []

    if has_carbon:
        ordered.append("C")
        if "H" in counts:
            ordered.append("H")
        remainder = sorted(element for element in elements if element not in ("C", "H"))
    else:
        remainder = sorted(elements)

    ordered.extend(remainder)

    return "".join(f"{element}{_format_count(counts[element])}" for element in ordered)


def normalize_formula_to_hill(formula: str) -> str:
    """
    Parse any reasonably-formatted composition string and re-emit it
    in Hill notation, so "cu1", "Cu", "CU1", and "Cu1" all normalize
    to the same string ("Cu") -- the representation the rest of the
    app (packed composition cache) compares against.

    Returns "" if nothing recognizable was found (e.g. an empty or
    garbled field); callers should fall back to the raw text in that
    case rather than silently blanking the field out.
    """
    if not formula or formula.strip().upper() in {"N/A", "PARSE_ERROR", "UNKNOWN", "NONE", "NULL"}:
        return ""
    text = re.sub(r"\s+", "", formula.strip())
    token = re.compile(r"([A-Z][a-z]?)([0-9]+(?:\.[0-9]*)?|\.[0-9]+)?")
    counts = {}
    pos = 0
    try:
        with localcontext() as context:
            context.prec = 100
            while pos < len(text):
                match = token.match(text, pos)
                if match is None or match[1] not in KNOWN_ELEMENTS:
                    break
                symbol, value = match.groups()
                count = Decimal(value or "1")
                if count:
                    counts[symbol] = counts.get(symbol, Decimal(0)) + count
                pos = match.end()
            if pos == len(text):
                return to_hill_formula(counts)
    except (InvalidOperation, ValueError, OverflowError):
        return ""
    return to_hill_formula(parse_composition_to_counts(formula))


def parse_excluded_elements(text: str) -> set[str]:
    """
    Parse a free-typed "elements to exclude" field -- comma and/or
    whitespace separated, any case, with or without a trailing count
    like "Cu1" -- into a set of canonical element symbols.
    """
    if not text:
        return set()

    excluded: set[str] = set()

    for token in re.split(r"[,\s]+", text.strip()):
        token = token.strip()
        if not token:
            continue

        symbol_part = re.match(r"[A-Za-z]+", token)
        if not symbol_part:
            continue

        symbol = canonicalize_element_symbol(symbol_part.group(0))
        if symbol is not None:
            excluded.add(symbol)
        else:
            # Accept properly capitalized contiguous symbols, e.g. FeO.
            parts = re.findall(r"[A-Z][a-z]?", symbol_part.group(0))
            if "".join(parts) == symbol_part.group(0) and all(p in KNOWN_ELEMENTS for p in parts):
                excluded.update(parts)

    return excluded


def format_excluded_elements(excluded_elements: Iterable[str]) -> str:
    """Canonical display form for the exclusion field: sorted, comma-separated."""
    return ", ".join(sorted(set(excluded_elements)))


def composition_has_excluded_element(
    composition: str,
    excluded_elements: Iterable[str],
) -> bool:
    """
    True if `composition` contains any element in `excluded_elements`.

    An unresolved composition (e.g. "N/A", or empty) never matches --
    structures whose composition couldn't be looked up are kept rather
    than silently dropped by the filter.
    """
    excluded = set(excluded_elements)
    if not excluded or not composition or composition == "N/A":
        return False

    present = set(parse_composition_to_counts(composition).keys())
    return not present.isdisjoint(excluded)
