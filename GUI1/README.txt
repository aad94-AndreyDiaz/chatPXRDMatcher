# PXRD Cache Matcher — Architecture README

## 1. What this application is

A Tkinter desktop GUI (entry point: **`pxrd_gui.py`**) that identifies an
unknown powder X-ray diffraction (PXRD) pattern by scoring it against a large
pre-computed cache of simulated structure patterns (derived from CIF/POSCAR
files), then lets the user visualize the best matches and export results.

**Pipeline, once per run:**

1. **Normalize** — parse a raw experimental 2θ/intensity file (almost any
   `.dat` / `.xy` / `.csv` layout) and put it on the same `sqrt(I/Imax)`
   intensity scale the cache was built with.
2. **Match** — score the normalized pattern against every cached structure
   using a numba-jitted "subclass" scoring method, parallelized across a
   `multiprocessing.Pool`.
3. **Visualize / Export** — plot the experimental pattern stacked against any
   candidate match, and export a ranked match-list CSV plus a comparison PNG.

**Extra features layered on top of the core match:**

- **2θ perturbation experiments** — re-run the whole pipeline at several
  shifted copies of the experimental pattern (to test peak-shift
  sensitivity). Each shift gets its own Results tab, figure, and CSV.
- **Target composition report** — if the user already knows the material's
  identity, report where cached structures of that *exact* composition rank
  globally (scored directly, bypassing the worker pool).
- **Element exclusion filter** — drop cached structures containing specified
  elements (e.g. carbon, a common sample-mount interferent) from the bulk
  search *before* scoring.
- **Compositional Guess** — a browsing-only feature: bucket every cached
  structure whose composition reduces (by GCD) to the same formula as a
  user-typed guess (e.g. `Cu2O2` also surfaces `CuO`), for eyeball comparison
  against the experimental pattern. Never scored, never affects the bulk
  search or the target-composition report.

---

## 2. Running it (for users)

```bash
python pxrd_gui.py
```

or, on the cluster:

```bash
bash /project/tyson/aad94/GUI/run_pxrd_gui.sh
```

`run_pxrd_gui.sh` always `cd`s into the GUI directory first (so it works from
anywhere), loads the `Miniforge3` module, activates the `NewDiffractGPT01`
conda environment, and launches the GUI. It needs a display (X11 forwarding,
VNC, or an OnDemand desktop session), and numpy, numba, and matplotlib must
be importable in that environment.

> **Known inconsistency to fix:** there are currently two copies of the
> launch script in this project — `pxrd_gui.sh` (correct, runs
> `python pxrd_gui.py`) and a second `run_pxrd_gui.sh` that runs
> `python pxrd_app.py` instead. `pxrd_app.py` does not set up the theme or
> call `root.mainloop()` itself the way `pxrd_gui.py`'s `main()` does — the
> wrong-entry-point copy should be deleted or fixed before it's used, so it
> doesn't silently diverge from the real launcher.

All runtime configuration is edited live from the **Settings** tab — there
are no separate CLI flags. A typical session:

1. Point **Settings → Cache file (.npz)** and **Composition CSV** at your
   data (or leave the defaults).
2. Browse to an experimental pattern file at the top of the window.
3. Optionally turn on perturbation experiments, an element-exclusion list, a
   known target composition, and/or a Compositional Guess in Settings.
4. Click **Run Matching**. Progress and worker-pool logs stream into the
   **Log** tab; each completed shift gets its own tab in **Results / Plot**.
5. Use the **Composition Target Search** bar (pinned above the Results
   notebook) at any time — including after every run finishes — to check
   whether a given composition turned up anywhere across all completed runs.
6. Figures and match-list CSVs auto-save after every run; **Save Figure** /
   **Save Match List** buttons on each run tab let you re-save manually.

---

## 3. File map and responsibilities (for developers / AI agents)

| File | Role |
|---|---|
| `pxrd_gui.py` | **Entry point.** Creates the Tk root, applies the `clam` ttk theme if available, instantiates `PXRDMatcherApp`, runs the mainloop. |
| `pxrd_gui.sh` | Cluster launch script (module load → conda activate → `python pxrd_gui.py`). Not imported by anything. |
| `pxrd_config.py` | `MatchConfig` dataclass — the single source of truth for every tunable setting: instrument geometry, intensity-quality curve, missing-peak penalty, subclassing, reporting, target/guess compositions, the excluded-elements string, file paths, parallelism, and perturbation settings. Has `resolved_mmap_dir()` to derive the mmap cache directory from `cache_file` when `mmap_dir` is left unset. |
| `pxrd_elements.py` | Pure string/dict logic with no Tk or numpy-cache dependency, so it's cheap to unit test. `KNOWN_ELEMENTS` table; `parse_composition_to_counts` (case-insensitive formula parser, 2-letter symbols tried before 1-letter); `to_hill_formula` / `normalize_formula_to_hill` (canonical formula string); `parse_excluded_elements` / `format_excluded_elements` / `composition_has_excluded_element` for the exclusion-filter field. |
| `pxrd_composition.py` | Bridges cached structure names ↔ the composition CSV. `generate_lookup_keys` / `get_composition` handle the `AlexConvHull_` / `OQMD_` / `MP_mp_` / etc. prefixes and OQMD's `structure_<id>` aliasing; `load_composition_lookup` reads the CSV (accepts either a `filename` or `full_file_path` column); `find_structures_by_composition` (exact Hill match, used by the target-composition report); `find_structures_by_reduced_composition` / `reduce_formula` / `reduced_hill_key` (GCD-reduced match, used by Compositional Guess); `build_structure_composition_index` / `filter_excluded_structures` (element-exclusion filter). |
| `pxrd_parsing.py` | Experimental file I/O. `parse_experimental_file` tries two strategies in order: (A) strip any line containing letters, then read every number left in reading order (handles one-pair-per-line `.dat`/`.xy` files and plain two-column CSVs); (B) CSV token parsing for `name,2theta1 int1,2theta2 int2,...`-style rows, skipping non-numeric leading tokens. `theta_to_d` / `normalize_intensity` (`sqrt(I/Imax)` scaling — matches the cache); `load_and_normalize_experimental`; `compute_experimental_d_windows` (per-peak ± d-spacing tolerance derived from the 2θ tolerance setting). |
| `pxrd_cache.py` | NPZ cache lifecycle. `extract_cache_members_streaming` unzips `flat_d.npy` / `flat_i.npy` / `offsets.npy` / `names.npy` / `wavelength.npy` into a memory-mapped directory using bounded-buffer streaming I/O, with an atomic replace via a temp dir; `mmap_cache_is_valid` checks shape/consistency/wavelength before reusing an existing extraction; `open_parent_memmaps` opens the mmaps for the main process; `make_peak_balanced_ranges` partitions structures into worker chunks balanced by cumulative peak count, with an optional `indices` subset for the exclusion filter; `get_pattern_for_structure` / `to_intensity_scale` support plotting. |
| `pxrd_scoring.py` | Numba scoring kernels + multiprocessing worker plumbing. `score_subclass` (njit) is the core per-structure match score: bins experimental peaks into `subclass_edges` d-spacing strata, finds simulated peaks within tolerance via `lower_bound_peak` binary search, weights by position + `intensity_match_quality`, averages per-active-subclass, and penalizes missing peaks. `score_range_keep_top_n_subclass` scores a range of structures addressed via a worker-local `indices` array (not raw structure index — see §6) and keeps a local top-N plus per-target "beat counts". `initialize_worker` / `process_structure_range` are the `Pool` initializer/task function (module-level `WORKER_*` globals populated once per worker process). `merge_worker_top_results` / `merge_target_beat_counts` combine results across workers. `precompile_numba_functions` warms up the JIT before the real run. |
| `pxrd_pipeline.py` | Orchestration. `PipelineResult` dataclass holds everything one run produces: experimental arrays, `top_rows`, `target_report`, `compositional_guess_bucket`, exclusion-filter bookkeeping (`excluded_elements`, `number_of_structures_scored`), open cache memmaps, and timings. `run_matching_pipeline(cfg, exp_path, log, progress_cb, two_theta_shift)` is the single top-level function: parses/normalizes/shifts the experimental pattern → computes d-windows → loads the composition lookup → builds subclass edges → extracts/opens the cache → applies the element-exclusion filter → resolves target-composition indices and scores them directly (bypassing the pool) → builds the Compositional Guess bucket against the *full, unfiltered* cache → partitions the filtered structure set into worker ranges → runs a `multiprocessing.Pool` (fork context) over `pxrd_scoring.process_structure_range` → merges results → assembles `top_rows` / `target_report` → returns `PipelineResult`. |
| `pxrd_app.py` | `PXRDMatcherApp` — the Tk shell. Owns `self.cfg` (a `MatchConfig`), `msg_queue`, `worker_thread`. Builds the top bar (experimental-file entry + Run button), the progress bar/status label, and the `Settings` / `Log` / `Results / Plot` notebook (delegating tab construction to the mixins below). `_on_run` collects config, generates the perturbation shift array, and starts `_worker_entry` in a daemon thread. `_worker_entry` calls `run_matching_pipeline` once per shift and posts `("log"/"progress"/"run_done"/"all_done"/"error", ...)` tuples onto `msg_queue`. `_poll_queue` (driven by `root.after(100, ...)`) is the **only** place UI widgets are touched, since Tk is not thread-safe — this is the required landing spot for any new cross-thread signal. |
| `pxrd_gui_settings.py` | `SettingsMixin` (mixed into `PXRDMatcherApp`). Builds the scrollable Settings tab (mouse-wheel-bound `Canvas` + `Scrollbar` wrapping a `Frame`, needed because ~20 grid rows across several `LabelFrame` sections don't all fit on a small screen): cache/composition file pickers, numeric fields (wavelength, tolerance, intensity-quality curve, subclass count, top-N, nproc, ranges-per-process), the element-exclusion field (normalized via `pxrd_elements` on focus-out), perturbation controls, the target-composition field (normalized to Hill notation on focus-out), the Compositional Guess field (normalized to reduced-Hill on focus-out), and output path fields. `_collect_config()` reads every widget into a fresh, validated `MatchConfig` (raises `ValueError` on bad input — caught by `pxrd_app._on_run`). `_generate_perturbation_shifts(cfg)` builds the `np.linspace` of 2θ shifts (or `[0.0]` if disabled or count == 1). |
| `pxrd_gui_results.py` | `ResultsMixin`. Builds the Results/Plot notebook: **one tab per perturbation run** (`_create_run_view`), each with an inner notebook containing a "Top Matches" `Treeview` and, when the Compositional Guess bucket is nonempty, a second "Compositional Guess (N)" tab (`_populate_bucket_tab`). Both trees drive the same embedded matplotlib `Figure` / `FigureCanvasTkAgg` via `_plot_match_for_view` (double-clicking a row in either tree plots it; guess-tab rows pass `score=None` since they're unscored). Y-axis (`sqrt(Intensity)` / `Intensity`) and X-axis (`2theta` / `d-spacing`) toggles are shared across all run tabs (`self.y_axis_mode` / `self.x_axis_mode` live on the app). Also builds two things that live **outside** the per-run notebook so they survive across new run batches: the pinned **Composition Target Search** bar (searches, per-run-per-structure-deduplicated, across every run currently held), and a scrollable container (canvas + scrollbar) wrapping the run notebook and axis controls. `_on_pipeline_done` is called from `pxrd_app._poll_queue` on `"run_done"`: populates the tree, logs target/compositional-guess summaries, plots the best match, and triggers auto-save via `ExportMixin`. |
| `pxrd_gui_export.py` | `ExportMixin`. Resolves output figure/CSV paths — a user-specified path, or `<exp_file>_comparison.png` / `<exp_file>_matches.csv` alongside the experimental file by default; perturbation runs get an automatic `_shift_p0.3` / `_shift_m0.3`-style filename suffix (`_shifted_output_path` / `_format_shift_for_filename`). `_write_matchlist_csv` writes a metadata-header block (experimental file, shift, perturbation settings, cache file, excluded elements, structures scored vs. total, timings) followed by the ranked match table and, if present, the target-composition report. Both figure and match-list are auto-saved after every run (`_auto_save_*`) and are also manually savable per-tab via buttons wired in `pxrd_gui_results._create_run_view`. |

---

## 4. Execution / data flow (single run)

```
pxrd_gui.py
  └─ PXRDMatcherApp.__init__ (pxrd_app.py)
       ├─ SettingsMixin._build_settings_tab      (pxrd_gui_settings.py)
       ├─ ResultsMixin._build_results_tab        (pxrd_gui_results.py)
       └─ (log tab built inline in pxrd_app.py)

User clicks "Run Matching"
  └─ PXRDMatcherApp._on_run
       ├─ SettingsMixin._collect_config()                    -> MatchConfig
       ├─ SettingsMixin._generate_perturbation_shifts(cfg)   -> np.ndarray of shifts
       └─ spawn daemon thread -> _worker_entry(cfg, exp_path, shifts)
            for each shift:
              run_matching_pipeline(cfg, exp_path, log, progress_cb, shift)   (pxrd_pipeline.py)
                ├─ pxrd_parsing.load_and_normalize_experimental / compute_experimental_d_windows
                ├─ pxrd_composition.load_composition_lookup
                ├─ pxrd_cache.extract_cache_members_streaming / open_parent_memmaps
                ├─ pxrd_composition.filter_excluded_structures          (exclusion filter)
                ├─ pxrd_composition.find_structures_by_composition      (target report)
                ├─ pxrd_scoring.score_subclass                          (target scoring, main process)
                ├─ pxrd_composition.find_structures_by_reduced_composition (Compositional Guess bucket)
                ├─ pxrd_cache.make_peak_balanced_ranges(indices=...)
                ├─ multiprocessing.Pool(initializer=pxrd_scoring.initialize_worker,
                │                        pxrd_scoring.process_structure_range)
                ├─ pxrd_scoring.merge_worker_top_results / merge_target_beat_counts
                └─ returns PipelineResult
              msg_queue.put(("run_done", result, run_number, total_runs))
       msg_queue.put(("all_done", total_runs))

Main thread: PXRDMatcherApp._poll_queue (every 100 ms)
  └─ on "run_done": ResultsMixin._on_pipeline_done
       ├─ builds a new Results tab                          (_create_run_view)
       ├─ plots the best match                               (_plot_match_for_view)
       └─ ExportMixin._auto_save_figure_for_view / _auto_save_matchlist_for_view
```

---

## 5. Key data structures

- **`MatchConfig`** (`pxrd_config.py`) — dataclass carrying every setting;
  constructed fresh by `SettingsMixin._collect_config()` on each Run click
  and threaded explicitly through the entire pipeline (never read from
  module globals).
- **`PipelineResult`** (`pxrd_pipeline.py`) — dataclass returned by one
  `run_matching_pipeline` call: experimental arrays, `top_rows`
  (`(rank, display_id, full_name, score, composition, structure_index)`),
  `target_report`, `compositional_guess_bucket`
  (`(display_id, full_name, composition, structure_index)` list),
  exclusion-filter bookkeeping (`excluded_elements`,
  `number_of_structures_scored`), open cache memmaps, and timings. This is
  the object the Results/Export mixins consume.
- **`view` dict** (built in `ResultsMixin._create_run_view`) — per-run UI
  state: the `PipelineResult`, Tk widgets (tree(s), figure, canvas), and
  id→structure-index maps used for double-click plotting. Not persisted
  outside the running app.
- **Composition lookup** (`dict[str, str]`, built by
  `pxrd_composition.load_composition_lookup`) — maps every filename/alias
  variant to a `reduced_composition` string from the composition CSV.
- **NPZ cache layout** (validated by `pxrd_cache.mmap_cache_is_valid`) — a
  zip archive containing `flat_d.npy`, `flat_i.npy` (parallel, flattened
  d-spacing/intensity arrays across all structures), `offsets.npy`
  (CSR-style per-structure start offsets, length = `names.size + 1`),
  `names.npy`, and `wavelength.npy`. Extracted once into a sibling
  `<cache>_mmap` directory and reused across runs while valid.

---

## 6. Conventions / invariants an AI agent should preserve when editing

- **Intensity scale**: both the cache and the experimental pattern are
  normalized to `sqrt(I / Imax) * 100` for scoring *and* plotting
  (`pxrd_parsing.normalize_intensity`, `pxrd_cache.get_pattern_for_structure`).
  `pxrd_cache.to_intensity_scale` converts back to linear scale for display
  only — never re-derive intensity scaling ad hoc elsewhere.
- **Everything is d-spacing based internally**: 2θ is converted to d via
  Bragg's law (`λ = 2d·sinθ`) before tolerance windows and scoring are
  computed; 2θ is only reconstructed for display/plotting
  (`pxrd_cache.get_pattern_for_structure`).
- **Cache wavelength must match `cfg.wavelength`**
  (`pxrd_cache.open_parent_memmaps` raises `ValueError` otherwise) — always
  re-extract/rebuild if the cache's wavelength changes.
- **`MatchConfig` is never read from module-level constants** — every
  scoring/parallelism parameter is passed explicitly through the call chain
  (`cfg` → `run_matching_pipeline` → `initialize_worker` → module-level
  `WORKER_*` globals inside each forked process). Do not reintroduce
  hard-coded module constants; add new tunables to `MatchConfig` instead.
- **Element-exclusion vs. target composition vs. Compositional Guess are
  intentionally independent code paths**: the exclusion filter only affects
  the bulk cache search (`included_indices` passed to workers); the
  target-composition report always scores the user's exact typed
  composition directly, regardless of exclusions; the Compositional Guess
  bucket is built against the *full* unfiltered cache and is never scored.
  Keep these three paths separate when modifying
  `pxrd_pipeline.run_matching_pipeline`.
- **`indices`-aware worker ranges**: `pxrd_cache.make_peak_balanced_ranges`
  and `pxrd_scoring.score_range_keep_top_n_subclass` operate on *positions
  into an `indices` array*, not raw structure indices, whenever a subset
  (the exclusion filter) is active. When `indices` is the full `0..N-1`
  range, position == structure index. Any change to range partitioning must
  preserve this indirection — see the `WORKER_INDICES` global and
  `process_structure_range`'s docstring in `pxrd_scoring.py`.
- **All Tk widget mutation happens on the main thread**, driven by
  `PXRDMatcherApp._poll_queue`. The background worker thread only ever calls
  `log(...)` / `progress_cb(...)`, which push tuples onto `msg_queue` — never
  touch `self.vars`, trees, or the figure from `_worker_entry` /
  `run_matching_pipeline`.
- **Composition CSV filename matching is alias-based, not exact**:
  `pxrd_composition.generate_lookup_keys` intentionally generates multiple
  candidate keys (stripped conversion prefixes, OQMD `structure_<id>`
  variants) because the CIF→POSCAR naming convention and the CSV's own
  filename convention don't agree. `CONVERSION_KEY_PREFIXES` is sorted
  longest-first — preserve this ordering if adding new prefixes, so a prefix
  that is itself a prefix of another key isn't matched prematurely.
- **Formula parsing is deliberately lenient**:
  `pxrd_elements.parse_composition_to_counts` tries a 2-letter element
  symbol before falling back to 1-letter, case-insensitively, and silently
  skips unrecognized characters rather than raising — this is what lets
  hand-typed target/exclusion/guess fields tolerate inconsistent casing, but
  means genuinely ambiguous input (e.g. `"CO"`) resolves in favor of the
  2-letter element (Co) over Carbon+Oxygen.
- **Auto-save happens after every run** (figure + match-list CSV), not just
  on manual button click — perturbation runs rely on the shift-suffixed
  filename helpers in `pxrd_gui_export.py` to avoid overwriting each other.

---

## 7. Where to make common changes

| Task | File(s) |
|---|---|
| Change the scoring math / matching algorithm | `pxrd_scoring.py` (`score_subclass`, `score_range_keep_top_n_subclass`) |
| Add/change a Settings-tab field or default | `pxrd_config.py` (add field to `MatchConfig`) + `pxrd_gui_settings.py` (`_build_settings_tab`, `_collect_config`) |
| Change experimental-file parsing / supported formats | `pxrd_parsing.py` |
| Change how cached structure names map to compositions | `pxrd_composition.py` (`CONVERSION_KEY_PREFIXES`, `generate_lookup_keys`) |
| Change cache file format / extraction | `pxrd_cache.py` (`mmap_paths`, `extract_cache_members_streaming`, `mmap_cache_is_valid`) |
| Change element-exclusion or Compositional Guess behavior | `pxrd_elements.py` (parsing) + `pxrd_composition.py` (filtering/bucketing) + `pxrd_pipeline.py` (wiring) |
| Add a new perturbation-style multi-run feature | `pxrd_gui_settings.py` (`_generate_perturbation_shifts`) + `pxrd_app.py` (`_worker_entry`) |
| Change what's shown per run in the Results tab | `pxrd_gui_results.py` |
| Change CSV/figure export format or auto-save naming | `pxrd_gui_export.py` |
| Add a new field to the exported match-list CSV | `pxrd_pipeline.py` (add to `PipelineResult`) + `pxrd_gui_export.py` (`_write_matchlist_csv`) |
| Change window layout / add a new top-level tab | `pxrd_app.py` (`_build_widgets`) |

---

## 8. Dependencies

- **numpy** — array math, `.npy`/memmap I/O.
- **numba** (`njit`, `set_num_threads`) — JIT-compiled scoring kernels; each
  worker process calls `set_num_threads(1)` since parallelism is achieved
  via `multiprocessing`, not numba threading.
- **matplotlib** (`TkAgg` backend, `FigureCanvasTkAgg`) — embedded
  comparison plots.
- **tkinter** (`ttk`, `filedialog`, `messagebox`, `scrolledtext`) — GUI.
- Standard library: `multiprocessing` (fork context), `threading`, `queue`,
  `csv`, `zipfile`, `pathlib`, `dataclasses`, `re`, `heapq`.
- No network access, no database; all I/O is local files (cache `.npz`,
  composition CSV, experimental pattern file, output PNG/CSV).