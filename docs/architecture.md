# Architecture and migration notes

## Module map

| Previous file (GUI1/) | New module |
| --- | --- |
| pxrd_gui.py | frontend/src/pxrd_frontend/app/launcher.py |
| pxrd_app.py | frontend/src/pxrd_frontend/app/window.py |
| pxrd_gui_settings.py | frontend/src/pxrd_frontend/views/settings.py |
| pxrd_gui_results.py | frontend/src/pxrd_frontend/views/results.py |
| pxrd_gui_help.py | frontend/src/pxrd_frontend/views/help.py |
| pxrd_gui_export.py | frontend/src/pxrd_frontend/services/export.py + backend/src/pxrd_backend/reporting/matchlist.py |
| pxrd_config.py | backend/src/pxrd_backend/config/settings.py + config/paths.py |
| pxrd_elements.py | backend/src/pxrd_backend/chemistry/elements.py |
| pxrd_composition.py | backend/src/pxrd_backend/chemistry/composition.py |
| pxrd_parsing.py | backend/src/pxrd_backend/data/experimental.py |
| pxrd_cache.py | backend/src/pxrd_backend/data/cache.py |
| pxrd_scoring.py | backend/src/pxrd_backend/matching/scoring.py |
| pxrd_pipeline.py | backend/src/pxrd_backend/matching/pipeline.py |
| pxrd_gui.sh / run_pxrd_gui.sh | scripts/run_pxrd_gui.sh |
| build_exe.py | build_exe.py (root) |
| NewDiffractGPT01.yml | layer-specific requirements and package manifests |

The former `GUI1/` wrapper, duplicated `combined_pxrd.py` and
`chained_files.txt` source snapshots, and full cluster environment export
are no longer part of the active source tree. They remain in Git history
at commit `fffa9a07b2c0cfddb934497e3b114204efca5969`. The original long
architecture README is also available at that commit.

## Runtime boundary

```text
run_pxrd.py
   -> frontend.app.launcher -> frontend.app.window
      -> views.settings -> backend.config.settings
      -> background thread -> backend.matching.pipeline
         -> data.experimental / chemistry.composition / data.cache
         -> matching.scoring (multiprocessing workers + Numba JIT)
      <- PipelineResult / queued progress messages
      -> views.results -> matplotlib Tk canvas
      -> services.export -> reporting.matchlist (pure CSV writer)
```

The reusable backend API is `run_matching_pipeline(cfg, exp_path, log,
progress_cb, two_theta_shift=0.0)` in `pxrd_backend.matching.pipeline`.
The frontend is the only layer that mutates Tk widgets and does so via the
existing main-thread queue poller. For programmatic use, pass a
`MatchConfig` and ordinary Python callbacks. On Windows/macOS invoke
multiprocessing from a guarded `if __name__ == "__main__":` entry point.
The launcher calls `freeze_support()` before importing the GUI.

## Scientific invariants preserved

- Internal matching uses d-spacing, with Bragg conversion from experimental
  2theta. The scoring scale is sqrt(I/Imax), while display traces use 0–100.
- The Numba scoring math and cache format are retained; filenames and
  composition aliases continue to resolve to the same structures.
- The cache NPZ contains `flat_d.npy`, `flat_i.npy`, `offsets.npy`,
  `names.npy`, and `wavelength.npy`; extraction is memory-mapped.
- The element exclusion filter affects the bulk search only. Known target
  compositions are scored directly, and reduced-composition guesses are
  browsed against the full cache without changing scoring.
- Worker ranges index into the selected structure-index array, not
  directly into the cache when filtering is active.
- Linux retains the existing fork worker context; Windows/macOS use spawn.
  No build-time rewriting of the matching pipeline is necessary.
- Each perturbation gets its own result tab and distinct export filename.
  Output formats and plotting controls remain the same.

## Moving an existing checkout or build

1. Fetch the changed repository and start it from the root rather than GUI1.
2. Keep or move your existing data files into data/ (symlinks are fine), or
   select the existing file paths manually.
3. Rebuild the Windows program using the root build script; do not reuse
   old GUI1 build or dist directories.
4. For cluster launch scripts outside this repository, update the command
   to point to scripts/run_pxrd_gui.sh or run_pxrd.py. The old launchers
   were redundant and one invoked a non-entry-point module.

## Runtime presets and automatic reference discovery

- `frontend/config/runtime_defaults.py` is the single desktop startup preset.
  It creates the initial MatchConfig and display settings. The optional
  root-level `runtime_defaults.json` is a data-only override (no dynamic
  Python execution or rebuilding).
- `backend/data/discovery.py` resolves the explicitly configured path, searches
  the local data folder, and finally finds the newest eligible matching
  filename under Downloads (30-day modification-time cutoff by default).
- `frontend/services/reference_search.py` handles the startup lookup and
  per-file arrow buttons. It passes immutable request snapshots to a daemon
  thread and receives results via the application's existing message queue.
  A manually edited field is not overwritten by a stale background result.
- The backend does not access Downloads automatically when running headless;
  only the desktop interface requests discovery.
