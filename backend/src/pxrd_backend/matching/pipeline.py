"""
pxrd_backend/matching/pipeline.py
============================================================
PIPELINE RESULT + TOP-LEVEL PIPELINE
Ties parsing -> cache extraction -> embedded chemistry -> numba
worker-pool scoring together into one run, exactly as before.
============================================================
"""

from __future__ import annotations

import gc
import tempfile
import time
from dataclasses import dataclass
from multiprocessing import TimeoutError as PoolTimeout, get_context
from pathlib import Path
from typing import Optional

import numpy as np

from pxrd_backend.data.cache import (
    extract_cache_members_streaming,
    make_peak_balanced_ranges,
    mmap_paths,
    open_parent_memmaps,
)
from pxrd_backend.chemistry.composition import PackedCompositions, get_id

from pxrd_backend.config.settings import MatchConfig
from pxrd_backend.config.paths import resolve_project_path
from pxrd_backend.config.platform import worker_start_method
from pxrd_backend.chemistry.elements import composition_has_excluded_element, parse_excluded_elements
from pxrd_backend.data.experimental import compute_experimental_d_windows, load_and_normalize_experimental
from pxrd_backend.matching.progress import StageProgress
from pxrd_backend.matching.scoring import (
    initialize_worker,
    merge_target_beat_counts,
    merge_worker_top_results,
    precompile_numba_functions,
    process_structure_range,
    score_subclass,
)


class MatchingCancelled(Exception):
    """The caller requested cancellation at a safe checkpoint."""


@dataclass
class PipelineResult:
    exp_theta: np.ndarray
    exp_d: np.ndarray
    exp_display: np.ndarray
    two_theta_shift: float
    top_rows: list  # (rank, display_id, full_name, score, composition, structure_index)
    target_report: Optional[list]
    # Compositional Guess bucket: every cached structure whose
    # composition reduces to the same formula as
    # cfg.compositional_guess_composition, for side-by-side browsing
    # against the experimental pattern. Empty list if the feature was
    # off or found no matches. Each entry:
    # (display_id, full_name, composition, structure_index).
    compositional_guess_bucket: list
    number_of_structures: int
    # Structures actually scored in the bulk search, i.e. after the
    # composition filter removed forbidden elements or missing required
    # elements. Equal to number_of_structures when no filter is active.
    number_of_structures_scored: int
    excluded_elements: list  # canonical element symbols actually applied this run
    offsets: np.ndarray
    flat_d: np.ndarray
    flat_i: np.ndarray
    wavelength: float
    cfg: MatchConfig
    scoring_elapsed: float
    total_elapsed: float
    experimental_file: Optional[Path] = None


def run_matching_pipeline(
    cfg: MatchConfig,
    exp_path: Path,
    log,
    progress_cb,
    two_theta_shift: float = 0.0,
    *,
    cancel_check=None,
    stage_cb=None,
) -> PipelineResult:
    stage = StageProgress(log, stage_cb)
    check = cancel_check or (lambda: None)
    check()
    exp_path = resolve_project_path(exp_path)
    total_start = time.time()

    excluded_elements = parse_excluded_elements(cfg.excluded_elements)
    required_elements = parse_excluded_elements(cfg.included_elements)
    if required_elements & excluded_elements:
        raise ValueError("Required and excluded elements overlap.")

    log("========================================")
    log("PXRD GUI -- normalize + subclass match + visualize")
    log(f"Experimental file: {exp_path}")
    log(f"2theta perturbation: {two_theta_shift:+.6f} deg")
    log(f"NPZ cache:         {cfg.cache_file}")
    log(f"Subclass strata:   {cfg.subclass_count}")
    log(
        "Subclass guards:   "
        f"max share {cfg.subclass_max_share:g}, "
        f"unexplained-peak penalty {cfg.extra_peak_penalty:g}, "
        f"min sim intensity {cfg.extra_peak_min_intensity:g}, "
        f"shared-peak credit {cfg.shared_peak_credit:g}"
    )
    log(
        "Target composition: "
        f"{cfg.target_composition if cfg.target_composition_known else '(none -- switch is OFF)'}"
    )
    log(
        "Compositional guess: "
        f"{cfg.compositional_guess_composition if cfg.compositional_guess_enabled else '(none -- switch is OFF)'}"
    )
    log(
        "Excluded elements: "
        + (", ".join(sorted(excluded_elements)) if excluded_elements else "(none)")
    )
    log("Required elements: " + (", ".join(sorted(required_elements)) or "(none)"))
    log(f"Processes:          {cfg.nproc}")
    log("========================================")

    if cfg.nproc < 1:
        raise ValueError("Number of processes must be at least one.")

    stage.begin("Parsing experimental pattern")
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

    # Scoring-only copies, strongest experimental peaks first, so they claim
    # simulated peaks before weak ones. Plot arrays (exp_theta/exp_d/exp_display)
    # keep their original order.
    score_order = np.argsort(-exp_i, kind="stable")
    s_exp_d = np.ascontiguousarray(exp_d[score_order], dtype=np.float32)
    s_exp_i = np.ascontiguousarray(exp_i[score_order], dtype=np.float32)
    s_tol_minus = np.ascontiguousarray(exp_tol_minus[score_order], dtype=np.float32)
    s_tol_plus = np.ascontiguousarray(exp_tol_plus[score_order], dtype=np.float32)
    guard = cfg.guard_params()

    check()

    subclass_edges = np.linspace(
        float(np.min(exp_d)),
        float(np.max(exp_d)),
        cfg.subclass_count + 1,
    )
    subclass_edges[0] -= 1e-6
    subclass_edges[-1] += 1e-6

    # A strict cap can leave unused weight in sparse patterns. Report the
    # attainable ceiling, so a correct low raw score is not misleading.
    positive = s_exp_i > 0.0
    if not np.any(positive):
        raise ValueError("The experimental pattern contains no positive-intensity peaks.")
    occupied = np.unique(np.searchsorted(subclass_edges[1:], s_exp_d[positive], side="left")).size
    maximum_score = min(1.0, occupied * cfg.subclass_max_share)
    density_cutoff = min(cfg.extra_peak_min_intensity, float(np.min(s_exp_i[positive])))
    log(f"Occupied subclasses: {occupied}/{cfg.subclass_count}; "
        f"maximum possible score: {maximum_score:.6f}; "
        f"effective simulated-peak cutoff: {density_cutoff:.6g}")

    stage.begin("Preparing PXRD cache")
    extract_cache_members_streaming(cfg, log, cancel_check, stage.update)
    stage.begin("Opening memory-mapped cache")
    check()
    flat_d, flat_i, offsets, names, cached_wavelength = open_parent_memmaps(cfg)
    number_of_structures = names.size
    log(f"Cached structures:  {number_of_structures:,}")
    stage.begin("Opening embedded compositions")
    compositions = PackedCompositions.open(cfg.resolved_mmap_dir(), number_of_structures, check)
    known = compositions.coverage(check)
    log(f"Embedded full compositions: {known:,}/{number_of_structures:,} structures; "
        f"{compositions.formula_count - 1:,} unique formulas.")
    if known != number_of_structures:
        log(f"Unknown compositions: {number_of_structures - known:,}; retained in bulk matching "
            "but unavailable for chemistry searches.")

    # ------------------------------------------------------------
    # Composition filter: drop any structure missing a required element
    # or containing an excluded element from the bulk cache search *before*
    # partitioning work across the pool, so excluded structures are
    # never scored at all. This only affects the bulk search -- a
    # known target composition (below) is still looked up/scored
    # directly regardless of the exclusion list.
    # ------------------------------------------------------------
    if excluded_elements or required_elements:
        stage.begin("Filtering composition elements" if required_elements else "Filtering excluded elements",
                    compositions.formula_count - 1, "formulas")
        included_indices = compositions.filter_elements(required_elements, excluded_elements, check, stage.update)
        log(
            f"Requiring all: {', '.join(sorted(required_elements)) or '(none)'}; "
            f"excluding any: {', '.join(sorted(excluded_elements)) or '(none)'} -- "
            f"kept {included_indices.size:,} / {number_of_structures:,} structures."
        )
        if included_indices.size == 0:
            raise ValueError(
                "The element filter removed every cached structure. "
                "Loosen the required or excluded elements in Composition settings."
            )
    else:
        included_indices = np.arange(number_of_structures, dtype=np.int64)

    target_indices = np.empty(0, dtype=np.int64)
    if cfg.target_composition_known:
        stage.begin("Searching target composition", number_of_structures, "structures", cfg.target_composition)
        target_indices = compositions.find_exact(cfg.target_composition, check, stage.update)
        log(
            f"Found {len(target_indices):,} cached structure(s) "
            f"with composition '{cfg.target_composition}'."
        )
        if excluded_elements and composition_has_excluded_element(
            cfg.target_composition, excluded_elements
        ):
            log(
                "Note: the target composition itself contains an excluded "
                "element. It will still be scored/reported directly below -- "
                "the exclusion list only filters the bulk cache search."
            )
    else:
        log("Target composition switch is OFF -- skipping target-composition search.")

    # ------------------------------------------------------------
    # Compositional Guess: build a bucket of every cached structure
    # whose composition reduces (by GCD) to the same formula as the
    # user's guess, e.g. "Cu2O2" also finds structures stored as
    # "CuO". This is a browsing/comparison aid only -- it is built
    # against the FULL cache (not `included_indices`) since it should
    # not be affected by the element-exclusion filter, and it is never
    # scored, so it has no effect on the worker pool or top-N results.
    # ------------------------------------------------------------
    compositional_guess_bucket: list = []
    if cfg.compositional_guess_enabled and cfg.compositional_guess_composition.strip():
        stage.begin("Searching compositional guesses", number_of_structures, "structures",
                    cfg.compositional_guess_composition)
        guess_indices = compositions.find_reduced(cfg.compositional_guess_composition, check, stage.update)
        stage.begin("Building compositional-guess results", len(guess_indices), "structures")
        for i, structure_index in enumerate(guess_indices):
            if i % 512 == 0:
                check()
                stage.update(i, len(guess_indices), "structures")
            full_name = str(names[structure_index]).strip()
            compositional_guess_bucket.append(
                (
                    get_id(full_name),
                    full_name,
                    compositions.for_structure(int(structure_index)),
                    int(structure_index),
                )
            )
        log(
            "Compositional guess bucket: "
            f"{len(compositional_guess_bucket):,} structure(s)."
        )
    else:
        log("Compositional Guess switch is OFF -- skipping bucket build.")

    n_targets = len(target_indices)
    target_scores = np.zeros((1, n_targets), dtype=np.float64)

    if n_targets:
        stage.begin("Scoring known target structures", n_targets, "structures")
    for i, structure_index in enumerate(target_indices):
        if i % 128 == 0:
            check()
            stage.update(i, n_targets, "structures")
        peak_start = int(offsets[structure_index])
        peak_end = int(offsets[structure_index + 1])
        score = score_subclass(
            s_exp_d,
            s_exp_i,
            s_tol_minus,
            s_tol_plus,
            flat_d,
            flat_i,
            peak_start,
            peak_end,
            cfg.intensity_match_threshold,
            cfg.intensity_quality_near,
            cfg.intensity_quality_floor,
            cfg.intensity_quality_decay,
            cfg.missing_peak_penalty,
            guard,
            subclass_edges,
        )
        target_scores[0, i] = score

    check()
    stage.begin("Partitioning matching work")
    requested_ranges = cfg.nproc * cfg.ranges_per_process
    structure_ranges = make_peak_balanced_ranges(
        offsets, requested_ranges, indices=included_indices
    )
    if not structure_ranges:
        raise RuntimeError("No nonempty cache ranges were created.")

    log(f"Worker ranges:      {len(structure_ranges):,}")

    del flat_d, flat_i
    gc.collect()

    stage.begin("Compiling Numba scoring functions", detail="First-run compilation may take a while.")
    check()
    precompile_numba_functions(cfg)
    check()

    scoring_start = time.time()
    log("Starting worker pool (subclass method)...")

    context = get_context(worker_start_method())
    log(f"Worker start method: {context.get_start_method()}")
    worker_results = []
    # Shared counters report real per-structure work while each long range
    # scores. Each worker updates only its assigned range's own slot.
    shared_progress = context.RawArray("q", len(structure_ranges))
    counters = np.frombuffer(shared_progress, dtype=np.int64)
    total_to_score = int(included_indices.size)
    stage.begin("Scoring structures", total_to_score, "structures",
                "Starting worker pool; workers may compile kernels on first use.")
    mmap_dir_str = str(cfg.resolved_mmap_dir())

    # Pass a small pathname rather than copying millions of structure indices
    # into every spawned worker. Each child maps the same read-only array.
    with tempfile.TemporaryDirectory(prefix="pxrd-indices-") as directory:
        check()
        indices_path = Path(directory) / "indices.npy"
        np.save(indices_path, included_indices, allow_pickle=False)
        check()
        with context.Pool(
            processes=min(cfg.nproc, len(structure_ranges)),
            initializer=initialize_worker,
            initargs=(
                mmap_dir_str,
                s_exp_d,
                s_exp_i,
                s_tol_minus,
                s_tol_plus,
                target_scores,
                subclass_edges,
                str(indices_path),
                cfg.intensity_match_threshold,
                cfg.intensity_quality_near,
                cfg.intensity_quality_floor,
                cfg.intensity_quality_decay,
                cfg.missing_peak_penalty,
                cfg.top_n,
                guard,
                shared_progress,
            ),
            maxtasksperchild=8,
        ) as pool:
            completed = 0
            pending = pool.imap_unordered(
                process_structure_range,
                [(i, start, end) for i, (start, end) in enumerate(structure_ranges)], chunksize=1,
            )
            while completed < len(structure_ranges):
                # Poll between results so Stop does not wait for a long range.
                # Raising here exits the Pool context, terminating its workers.
                check()
                stage.update(min(total_to_score, int(counters.sum())), total_to_score,
                             "structures", f"{completed:,}/{len(structure_ranges):,} ranges completed")
                try:
                    result = pending.next(timeout=0.2)
                except PoolTimeout:
                    continue
                check()
                worker_results.append(result)
                completed += 1
                log(
                    f"Range {completed:,}/{len(structure_ranges):,} | "
                    f"structures {result['start']:,}:{result['end']:,} | "
                    f"PID {result['pid']} | {result['elapsed']:,.2f} sec"
                )
                progress_cb(completed, len(structure_ranges))
            stage.update(total_to_score, total_to_score, "structures",
                         f"{completed:,}/{len(structure_ranges):,} ranges completed")

    check()
    scoring_elapsed = time.time() - scoring_start

    stage.begin("Preparing ranked results")
    top_results = merge_worker_top_results(worker_results, cfg.top_n)
    target_beat_counts = merge_target_beat_counts(worker_results, n_targets)

    flat_d, flat_i, offsets, names, _ = open_parent_memmaps(cfg)

    number_of_structures_scored = int(included_indices.size)

    target_report = None
    if cfg.target_composition_known:
        target_report = []
        for i, structure_index in enumerate(target_indices):
            if i % 512 == 0:
                check()
            full_name = str(names[structure_index]).strip()
            display_id = get_id(full_name)
            score = target_scores[0, i]
            rank = int(target_beat_counts[i]) + 1
            # Percentile is relative to the population actually searched
            # (post element-exclusion), not the raw cache size, since
            # that's the population the rank was computed against.
            percentile = 100.0 * (1.0 - (rank - 1) / number_of_structures_scored)
            target_report.append(
                {
                    "display_id": display_id,
                    "full_name": full_name,
                    "score": float(score),
                    "rank": rank,
                    "of": number_of_structures_scored,
                    "percentile": percentile,
                    "structure_index": int(structure_index),
                    "composition": compositions.for_structure(int(structure_index)),
                }
            )

    top_rows = []
    for rank, (score, structure_index) in enumerate(
        top_results[: cfg.top_n],
        start=1,
    ):
        full_name = str(names[structure_index]).strip()
        display_id = get_id(full_name)
        composition = compositions.for_structure(int(structure_index))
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

    check()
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
        compositional_guess_bucket=compositional_guess_bucket,
        number_of_structures=number_of_structures,
        number_of_structures_scored=number_of_structures_scored,
        excluded_elements=sorted(excluded_elements),
        offsets=offsets,
        flat_d=flat_d,
        flat_i=flat_i,
        wavelength=cached_wavelength,
        cfg=cfg,
        scoring_elapsed=scoring_elapsed,
        total_elapsed=total_elapsed,
        experimental_file=exp_path,
    )
