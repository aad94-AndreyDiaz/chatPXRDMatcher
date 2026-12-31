# chatPXRDMatcher

A local research application for identifying candidate crystal structures by matching experimental powder X-ray diffraction (PXRD) peak lists against a precomputed reference database. The current browser-based interface uses a Python/Numba multiprocessing backend and a TypeScript frontend. The application is designed to run on the user's own computer or a separately configured compute host; it is not a hosted public website.

The audited inorganic reference-cache snapshot contains **5,215,598 entries** from 12 database prefixes. Reference data are supplied separately from the software.

## Quick start: Windows application

If you have already received the current Windows distribution, you do not need Python, Node.js, or a Git checkout.

1. Obtain the composition-enabled reference file, `CompositionCukaCache.npz`, from the research team or your authorized research data location.
2. Place the NPZ in your own Windows **Downloads** folder, or select its location manually in the application. Keep sufficient free disk space for the extracted memory-mapped cache.
3. Open `PXRD_Matcher_web_windows_amd64.exe` (for 64-bit x86 Windows). If using the ZIP distribution instead, extract the entire folder before launching its executable.
4. The application opens in your default browser at **http://127.0.0.1:8765**. Keep the launcher running.
5. In **Workspace**, click **Browse** next to **Experimental Pattern** and select a peak-list file (normally `.DAT`).
6. Confirm the reference cache path and matching settings, then select **Run matching**. Review the ranked results, diffraction overlays, and activity log.

On the first run, extracting the reference cache and compiling the numerical kernels can take time. Subsequent runs can reuse the extracted cache. To shut down the application, stop the launcher (Ctrl+C in its console).

## Run from source

Python 3.10 or newer is required (3.12 recommended). Use a virtual environment or an existing Conda environment.

```bash
git clone https://github.com/aad94-AndreyDiaz/chatPXRDMatcher.git
cd chatPXRDMatcher
python -m pip install -e ./backend -e ./frontend
python run_web.py
```

The web launcher starts a local Python HTTP service and opens the browser. Open http://127.0.0.1:8765 manually if necessary. Use `python run_web.py --port 8766` to select a different port, or `--no-browser` to suppress automatic browser launch. The installed `pxrd-web` entry point is also available.

The legacy Tkinter desktop interface remains available through `python run_pxrd.py` (or `python -m pxrd_frontend`). It requires Tk and a graphical desktop. The web service itself can run headlessly.

## Build the current executable

Build on the operating system and CPU architecture for which the artifact is intended. On Windows, use a Python environment with the project dependencies and PyInstaller:

```powershell
python -m pip install -e ./backend -e ./frontend pyinstaller
python build.py --mode web --onefile
```

The expected output on Windows x86-64 is:

```text
dist/PXRD_Matcher_web_windows_amd64.exe
```

To build a folder-based distribution instead, run `python build.py --mode web`, which creates `dist/PXRD_Matcher_web_windows_amd64.zip` on that platform. Distribute the ZIP and keep the extracted files together.

**Use `build.py --mode web` for the current browser application.** Running `build.py` without a mode builds the desktop fallback, and `build_exe.py` is the legacy Windows desktop builder. Use `--mode desktop` or `--mode both` only when those other distributions are wanted. macOS and Linux artifacts use their own platform and architecture names; a windowed macOS application uses the standard app bundle rather than one-file packaging.

The current generated JavaScript is tracked, so Node.js is not required for a native build unless the TypeScript sources are being modified. The reference cache is never bundled into the executable.

To update a source checkout, run `git pull --ff-only` and rebuild with the same command. Updating the source repository does not update previously distributed executables.

## Reference cache and experimental input

### Reference file

The current application requires a composition-enabled NPZ cache, normally named `CompositionCukaCache.npz`. It contains simulated diffraction peaks in flat arrays (`flat_d`, `flat_i`, `offsets`), structure identifiers (`names`), wavelength metadata and packed chemical composition fields. Required composition schema version 1 includes `composition_ids`, `composition_offsets`, `composition_utf8` and `composition_schema_version`. Older diffraction-only caches are not supported.

The application searches for the reference cache in the following order:

1. The configured path, relative to the runtime root or absolute.
2. The runtime root's `data/` directory, including subdirectories.
3. The **current host user's Downloads folder**, including subdirectories. Downloads matching the configured filename and modified in the last 30 days are eligible; the newest match wins. Duplicate-download filenames such as `CompositionCukaCache (1).npz` are supported.

Windows redirected Downloads locations and Linux XDG Downloads configuration are respected. This is not a developer-specific Downloads path. The search does not inspect ZIP archives or scan the entire computer. Explicit paths and files under `data/` do not have the Downloads age restriction. Use the cache field's Browse control or the search arrow to retry discovery if necessary.

Relative paths resolve against the checkout root or, for frozen Windows builds, the executable's directory. `PXRD_PROJECT_ROOT` can override the runtime root. The default extracted memory-map directory is a sibling of the NPZ, typically `CompositionCukaCache.npz_mmap`. The first extraction needs additional disk space; validated memory maps are reused automatically and stale ones are rebuilt. A custom mmap location or forced rebuild can be selected in settings.

### Experimental peak lists

Use a two-column experimental peak list, preferably in `.DAT` format: **2θ in degrees** and relative intensity. Numeric pairs in compatible `.xy`, `.txt` and CSV files are also supported. For example:

```text
2theta intensity
20.15 100.0
27.42 34.5
33.78 8.2
```

Supply detected peaks, not an entire raw diffraction profile. There is no automatic peak-finding stage in this workflow. The backend converts 2θ to d-spacing and uses square-root-normalized intensity for matching. The wavelength setting must agree with the cache wavelength; the built-in default is 1.5418 Å.

In the desktop-hosted browser application, Browse opens the host OS file dialog and uses the selected original path directly. In a headless environment, experimental Browse can import a file of up to 64 MiB into `data/experimental_uploads/`. The reference NPZ must be accessible to the backend and is not uploaded through the browser.

## Matching and analysis

Matching uses the shared Python backend, Numba scoring kernels, memory-mapped reference arrays, and multiprocessing. The experimental pattern is divided into d-spacing subclasses. Candidate peaks are evaluated using positional tolerance, intensity agreement and missing-peak penalties; subclass scores are combined into an overall ranking.

The existing subclass scoring framework includes the following safeguards:

- **Subclass influence cap:** limits the overall weight contributed by any one subclass, reducing dominance from experimental peaks concentrated in one region.
- **Unmatched simulated-peak penalty:** penalizes unexplained reference peaks above the configured intensity threshold, accounting for both their number and intensity rather than rewarding dense peak clusters.
- **Shared-peak protection:** by default, one simulated peak cannot earn full credit for several experimental peaks. Optional shared-peak credit is configurable.
- **Weak experimental peaks:** missing experimental peaks are penalized within their subclass, so matching strong clusters alone is insufficient evidence of a good match.

These are ranking safeguards, not a guarantee of correct phase identification. Scores can be negative and are not probabilities or percentage confidence. Compare candidate overlays, missing peaks, extra reference peaks, chemistry and instrument calibration before interpreting a result.

### Default application settings

| Setting | Initial value |
| --- | --- |
| Wavelength | 1.5418 Å |
| 2θ tolerance | 0.15° |
| Subclass count | 5 |
| Maximum subclass weight | 0.35 |
| Missing-peak penalty | 1.0 |
| Extra-peak penalty | 0.50 |
| Extra-peak minimum intensity | 0.10 (scoring intensity scale) |
| Shared-peak credit | 0.0 |
| Top matches retained | 60 |
| Worker processes | 1 |
| Ranges per process | 1 |
| Extraction buffer | 128 MiB |
| Element exclusions | C |
| Known composition / compositional guess | Disabled |
| Experimental perturbation | Disabled |

These are application startup defaults, not necessarily the independent backend API defaults. Change them in Workspace settings or set persistent startup presets as described below.

### Experimental perturbation

Enable perturbation when testing a possible systematic displacement of the experimental 2θ values. The application supports two modes:

- **Range:** test shifts across a symmetric interval from negative to positive angles. The initial range is ±0.30° with 7 sampled shifts.
- **Single shift:** apply exactly one signed angular shift. For example, `+0.03°` shifts the experimental peaks to higher 2θ, and `-0.03°` shifts them to lower 2θ.

The original experimental input file is not rewritten. Use the results to evaluate whether a calibration correction improves agreement; a shift should not substitute for scientific validation.

### Composition and results

- In Composition, enable the color-coded periodic table to require or exclude elements. Click a selected element again to clear it; right-click (or Ctrl-click) excludes it. The Require/Exclude controls also work with touch and keyboard. Turn the table off to edit the same comma- or space-separated symbol lists directly.
- Bulk matching requires every selected required element and rejects candidates containing any excluded element; additional unselected elements are allowed. Unknown compositions cannot satisfy required-element filters.
- A known target composition compares the complete, unreduced Hill formula and reports target candidates independently of the bulk element exclusions.
- A compositional guess compares reduced elemental ratios and provides a separate result bucket.
- Unknown compositions remain eligible for diffraction-only matching but cannot satisfy a chemistry query.

Workspace displays ranked candidates and diffraction overlays with 2θ or d-spacing and square-root-normalized or relative intensity display options. CSV match lists and PNG plots can be exported; blank output paths resolve beside the experimental input (or its imported copy in a headless session). The activity log reports progress by stage, including cache extraction, compositional filtering and scoring, rather than a single estimated total percentage.

**Stop** requests cancellation; a new run cannot start until resources have been released. Completed perturbation runs and exports are retained. A native compilation or export may need to finish before cancellation takes effect.

The browser also provides Sources & acknowledgements and Help tabs. Workspace panel widths and heights can be resized, reset and remembered by the browser.

## Reference sources and acknowledgements

The audited inorganic reference-cache snapshot has the following distribution. These are **cache entries**, not necessarily globally unique structures or counts of the complete upstream databases. Selecting a different cache does not dynamically change this audited snapshot.

| Database prefix | Source | Entries |
| --- | --- | ---: |
| Alex3D | Alexandria | 2,082,485 |
| AFLOW | AFLOW | 1,920,233 |
| OQMD | Open Quantum Materials Database | 477,332 |
| COD | Crystallography Open Database | 344,377 |
| PSSCAN175k | PBEsol / SCAN dataset | 176,694 |
| MP | Materials Project | 101,693 |
| Alex2D | Alexandria | 55,623 |
| AlexConvHull | Alexandria | 22,439 |
| MC3D | Materials Cloud 3D | 20,400 |
| RRUFF | RRUFF / AMCSD | 7,191 |
| Alex1D | Alexandria | 5,187 |
| MC2D | Materials Cloud 2D | 1,944 |
| **Total** | **9 source groups** | **5,215,598** |

We acknowledge the researchers, maintainers and contributors of these databases. Reference structures were processed to generate simulated PXRD patterns; the original database publications and applicable attribution requirements should be cited. The full bibliography, DOI links and processing notes are maintained in the application's **Sources & acknowledgements** tab and in [source_catalog.py](frontend/src/pxrd_frontend/source_catalog.py). Funding details have not yet been supplied.

## Startup configuration

The desktop and web interfaces share the initial settings in [runtime_defaults.py](frontend/src/pxrd_frontend/config/runtime_defaults.py). For a local deployment, copy [runtime_defaults.example.json](runtime_defaults.example.json) to `runtime_defaults.json` beside the executable or in the checkout root, and change only the desired keys. Missing keys retain their defaults; malformed overrides fall back to built-in settings with a warning.

Set `"nproc": 8` for eight workers, or `"nproc": null` to use automatic CPU detection (affinity, applicable container limits and SLURM allocation). The default application value is one worker, including on HPC unless changed. Settings are also editable during use. Local presets are not tracked or bundled.

## Architecture and repository outline

The TypeScript browser interface renders controls, plots and tables locally. The Python web service handles the host-side filesystem, matching, cache extraction, progress, and exports. The legacy Tkinter frontend uses the same backend directly. The backend does not import either frontend.

The local service is designed for single-user operation, not public or multi-user deployment. Computation runs on the machine hosting the Python service, not necessarily the machine displaying the browser. Reference data and numerical computation remain on that host. No internet connection is required after installation and acquisition of the reference cache.

```text
chatPXRDMatcher/
├── .github/
│   └── workflows/
│       └── platforms.yml
├── backend/  # Shared scientific matching engine
│   ├── src/
│   │   └── pxrd_backend/
│   │       ├── chemistry/
│   │       │   ├── composition.py
│   │       │   └── elements.py
│   │       ├── config/
│   │       │   ├── paths.py
│   │       │   ├── platform.py
│   │       │   └── settings.py
│   │       ├── data/
│   │       │   ├── cache.py  # Packed cache and memory mappings
│   │       │   ├── discovery.py
│   │       │   └── experimental.py
│   │       ├── matching/
│   │       │   ├── pipeline.py  # Matching and worker orchestration
│   │       │   ├── progress.py
│   │       │   └── scoring.py  # Numba subclass scoring and safeguards
│   │       └── reporting/
│   │           └── matchlist.py
│   ├── pyproject.toml
│   └── requirements.txt
├── data/  # Local reference data (not committed)
│   └── README.md
├── deployment/  # Docker and Apptainer definitions
│   ├── apptainer/
│   │   └── pxrd.def
│   └── docker/
│       └── Dockerfile
├── docs/
│   └── architecture.md
├── frontend/  # Browser and desktop frontend
│   ├── src/
│   │   └── pxrd_frontend/
│   │       ├── app/
│   │       │   ├── launcher.py
│   │       │   └── window.py
│   │       ├── components/
│   │       │   └── tooltip.py
│   │       ├── config/
│   │       │   └── runtime_defaults.py
│   │       ├── services/
│   │       │   ├── export.py
│   │       │   └── reference_search.py
│   │       ├── views/
│   │       │   ├── help.py
│   │       │   ├── results.py
│   │       │   └── settings.py
│   │       ├── web/
│   │       │   ├── assets/  # HTML, CSS and generated JavaScript
│   │       │   │   ├── app.js
│   │       │   │   ├── index.html
│   │       │   │   └── styles.css
│   │       │   ├── native_picker.py
│   │       │   ├── server.py
│   │       │   └── session.py
│   │       ├── __main__.py
│   │       └── source_catalog.py  # Source counts, citations and attribution
│   ├── tests/
│   │   ├── periodic-table.test.cjs
│   │   ├── settings-navigation.test.cjs
│   │   └── workspace-layout.test.cjs
│   ├── web_src/  # TypeScript source
│   │   ├── api.ts
│   │   ├── app.ts
│   │   ├── periodic-table.ts
│   │   ├── plot.ts
│   │   ├── settings-navigation.ts
│   │   ├── settings.ts
│   │   └── workspace.ts
│   ├── package-lock.json
│   ├── package.json
│   ├── pyproject.toml
│   ├── requirements.txt
│   └── tsconfig.json
├── scripts/
│   └── run_pxrd_gui.sh
├── tests/  # Python regression and browser smoke tests
│   ├── browser_smoke.py
│   ├── test_monorepo.py
│   ├── test_packed_compositions.py
│   ├── test_platform_web.py
│   ├── test_reference_discovery.py
│   ├── test_runtime_defaults.py
│   ├── test_source_catalog.py
│   ├── test_stage_progress.py
│   └── test_subclass_guards.py
├── .dockerignore
├── .gitignore
├── .pxrd-root
├── build_exe.py  # Legacy Windows desktop builder
├── build.py  # Current cross-platform native builder
├── README.md
├── run_pxrd.py  # Legacy Tkinter launcher
├── run_web.py  # Primary local-browser launcher
└── runtime_defaults.example.json  # Optional runtime settings template
```

Python package initializer files are omitted for readability. Reference data, extracted caches, local runtime presets, build output and installed dependencies are not tracked. See [architecture and migration notes](docs/architecture.md) for additional implementation context.

## Docker and Apptainer

### Docker (local browser)

From the checkout root:

```bash
docker build -f deployment/docker/Dockerfile -t pxrd-matcher .
docker run --rm -it -p 127.0.0.1:8765:8765 \
  --mount type=bind,source="$PWD",target=/workspace pxrd-matcher
```

Open http://127.0.0.1:8765. In PowerShell, use the mount argument `--mount "type=bind,source=$($PWD.Path),target=/workspace"`. On Linux, if required for the mounted directory's permissions, add `--user "$(id -u):$(id -g)"` before the image name. Put the NPZ and peak lists in the mounted checkout's `data/` directory or explicitly mount their locations. Host Downloads are not automatically visible inside the container. Docker Desktop's allocated CPU and RAM limit the available resources. Keep the published port restricted to loopback.

### Apptainer / HPC

On a Linux system supporting Apptainer, from the checkout root:

```bash
apptainer build pxrd.sif deployment/apptainer/pxrd.def
apptainer run --bind "$PWD:/workspace" pxrd.sif
```

Run within an appropriate allocated compute job and use the site's approved SSH forwarding or remote desktop procedure to access the service. The backend uses the compute node, not the laptop displaying the browser. Choose a worker count within the allocation, or enable automatic worker detection. Persistent data and outputs may be placed in the mounted workspace; a fast scratch filesystem is useful for extracted caches.

The fallback desktop launcher for Linux/HPC is `scripts/run_pxrd_gui.sh` and requires a graphical session.

## Development and tests

Install both Python packages, then run the regression suite:

```bash
python -m pip install -e ./backend -e ./frontend
python -m unittest discover -s tests -v
```

The browser frontend uses strict TypeScript in `frontend/web_src/`. To type-check, compile the generated JavaScript, and run the layout and navigation tests:

```bash
npm ci --prefix frontend
npm run check --prefix frontend
```

Commit the regenerated `frontend/src/pxrd_frontend/web/assets/app.js` when modifying TypeScript. To regenerate the static source attribution section after editing its Python catalog:

```bash
python frontend/src/pxrd_frontend/source_catalog.py
```

For the optional Chromium end-to-end smoke test:

```bash
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
```

Tests use synthetic reference datasets and temporary paths rather than the full research cache. The [platform workflow](.github/workflows/platforms.yml) defines cross-platform CI and native packaging.

