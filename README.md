# chatPXRDMatcher

A native desktop and local-browser PXRD cache matcher for identifying candidate crystal structures
from experimental powder X-ray diffraction patterns. The Tkinter frontend
and browser interfaces use the same Numba-accelerated multiprocessing backend.
All matching runs on the computer hosting the application; no cloud server,
remote compute, or internet connection is needed after installation.

## Repository outline

```text
chatPXRDMatcher/
├── frontend/                              # User interfaces and runtime controls
│   ├── package.json                       # TypeScript development scripts
│   ├── package-lock.json                  # Locked npm development dependency
│   ├── tsconfig.json                      # Strict TypeScript compiler configuration
│   ├── pyproject.toml                     # Frontend Python package
│   ├── requirements.txt                   # Frontend Python dependencies
│   ├── web_src/                           # Modern TypeScript browser frontend
│   │   ├── api.ts                         # Typed local backend requests/responses
│   │   ├── app.ts                         # UI controller, navigation and interactions
│   │   ├── settings.ts                    # Matching settings and field definitions
│   │   └── plot.ts                        # Client-side diffraction plots
│   └── src/pxrd_frontend/
│       ├── web/                           # Local browser service
│       │   ├── server.py                  # Loopback HTTP API and asset serving
│       │   ├── native_picker.py           # Native graphical file dialogs
│       │   ├── session.py                 # Run orchestration, progress and exports
│       │   └── assets/
│       │       ├── index.html             # Browser interface structure
│       │       ├── styles.css             # Responsive visual design
│       │       └── app.js                 # Generated TypeScript output (tracked)
│       ├── config/
│       │   └── runtime_defaults.py        # Shared initial runtime settings
│       ├── app/                           # Native Tkinter fallback
│       │   ├── launcher.py                # Desktop entry point
│       │   └── window.py                  # Desktop application and coordination
│       ├── components/
│       │   └── tooltip.py                # Reusable desktop hover tooltip
│       ├── services/
│       │   ├── export.py                 # Desktop figure export
│       │   └── reference_search.py       # Desktop reference search
│       ├── views/
│       │   ├── settings.py               # Desktop settings view
│       │   ├── results.py                # Desktop results and plots
│       │   └── help.py                   # Desktop help
│       └── __main__.py                   # Python module entry point
├── backend/                               # Shared scientific computation
│   ├── pyproject.toml                     # Backend Python package
│   ├── requirements.txt                  # NumPy, Numba and llvmlite dependencies
│   └── src/pxrd_backend/
│       ├── config/
│       │   ├── paths.py                   # Portable runtime and reference paths
│       │   ├── platform.py                # CPU allocation and worker policy
│       │   └── settings.py                # Matching configuration and validation
│       ├── chemistry/
│       │   ├── composition.py             # Packed composition access and filtering
│       │   └── elements.py                # Element/formula parsing and exclusion
│       ├── data/
│       │   ├── cache.py                   # PXRD cache extraction and memory mapping
│       │   ├── discovery.py               # Reference-file path discovery
│       │   └── experimental.py            # Experimental pattern parsing/conversion
│       ├── matching/
│       │   ├── pipeline.py                # Multiprocess matching orchestration
│       │   ├── progress.py                # Rate-limited stage telemetry
│       │   └── scoring.py                 # Numba scoring kernels and workers
│       └── reporting/
│           └── matchlist.py               # Ranked CSV report writer
├── deployment/
│   ├── docker/
│   │   └── Dockerfile                     # Local browser container
│   └── apptainer/
│       └── pxrd.def                       # Linux/HPC container definition
├── data/
│   ├── README.md                          # Reference-data instructions
│   └── [local reference data]             # User-supplied composition-enabled NPZ; ignored
├── docs/
│   └── architecture.md                    # Architecture and migration notes
├── scripts/
│   └── run_pxrd_gui.sh                    # Linux/SLURM desktop launcher
├── tests/
│   ├── test_monorepo.py                   # Scientific matching and package regression
│   ├── test_platform_web.py               # CPU/platform and local HTTP integration
│   ├── test_reference_discovery.py        # Reference lookup regression
│   ├── test_runtime_defaults.py           # Runtime preset and search flow tests
│   ├── test_stage_progress.py             # Composition filtering and scoring progress regression
│   └── browser_smoke.py                   # Chromium UI and end-to-end workflow
├── .github/
│   └── workflows/
│       └── platforms.yml                  # Cross-platform CI and packaging
├── .dockerignore                         # Docker build-context exclusions
├── .gitignore                            # Local data and generated file exclusions
├── .pxrd-root                            # Portable checkout-root marker
├── runtime_defaults.example.json         # Optional local settings template
├── run_web.py                            # Modern browser launch (localhost:8765)
├── run_pxrd.py                           # Native Tkinter fallback launch
├── build.py                              # Cross-platform native packaging
├── build_exe.py                          # Legacy Windows distribution builder
└── README.md                             # Project and deployment guide
```

Python package initializer files (`__init__.py`) are omitted for readability.
Local reference datasets, `runtime_defaults.json`, npm dependencies, Python
environments, extracted memory maps, and build output are not tracked.

**Dependency direction:** the TypeScript browser frontend communicates with
the local Python HTTP service, which imports the shared Python backend.
The Tkinter fallback also imports the backend directly. The backend never
imports the frontend. TypeScript is compiled during development; Node.js is
not needed by the deployed application.

## Run the application

Use Python 3.10+ (3.12 recommended) with Tk for the desktop application. From the repository root, using a virtual
environment or the desired Conda environment:

```bash
python -m pip install -e ./backend -e ./frontend
python run_pxrd.py
```

After installation, `python -m pxrd_frontend` also launches the application.
On Linux, install your distribution's Python Tk package if necessary.
An existing environment with NumPy, Numba, llvmlite, Matplotlib and Tk can
run the root launcher without editable installations.

### Wulver / Linux

Activate your existing environment first (and ensure X11, VNC, or an
OnDemand desktop is available):

```bash
module load Miniforge3
conda activate NewDiffractGPT01
bash /path/to/chatPXRDMatcher/scripts/run_pxrd_gui.sh
```

The shell script discovers the repository relative to itself; it does not
assume an HPC account, mount point, or current working directory.

## Local browser interface

Install the same packages as the desktop application, then:

```bash
python run_web.py
```

Open **http://127.0.0.1:8765** if the browser does not open automatically.
The optional `--port 8766` changes the port; `--no-browser` skips opening
the browser. After installation, `pxrd-web` is another entry point.
Tk and a windowing system are not required to run the web interface; native host file dialogs require an available graphical desktop and dialog toolkit.

The Workspace displays diffraction plots and ranked results on the left,
with independently scrollable matching settings on the right (stacked on
narrow screens). Activity log, Sources & acknowledgements, and Help have
their own tabs. Sources & acknowledgements documents the audited inorganic reference-cache snapshot (5,215,598 entries across 12 prefixes), links its counts to grouped citations and records attribution and processing notes. Funding details remain pending. The desktop Help window shares the same catalog. Edit pxrd_frontend/source_catalog.py and run python frontend/src/pxrd_frontend/source_catalog.py to regenerate the static web content.
**Stop** cancels the current matching batch and prevents another run until
the engine has released its resources. Finished perturbation runs and
their exports are retained; the interrupted run is not reported as complete.
An individual native compilation or file export may finish before Stop takes
effect. The scientific scoring and matching settings are unchanged.

HTML and CSS provide the light research-database interface. The structured
TypeScript frontend is compiled to JavaScript and renders controls, result
tables and diffraction plots directly in your browser. A private local Python service runs the original Numba and
multiprocessing engine. File paths, search, memory-mapped reference data,
composition filters, perturbation runs, reported matches, plot axes and
CSV/PNG exports use that local service. The browser does not upload the
reference cache or run the numerical kernels itself. All **Browse** buttons
(experimental pattern and PXRD cache) use the host operating
system's native file dialog and return the selected original path directly.
No files are copied or uploaded when that dialog is used; blank output paths
therefore save beside the original experimental file. On Linux, the dialog
uses the available GTK/KDE picker or falls back to Tk; Windows and macOS use
Tk's native file dialog. The graphical picker is isolated from the HTTP and
matching workers. Manual path entry and automatic reference discovery remain
available.

When the matching service has no graphical desktop (for example a headless
Docker or HPC run), enter reference paths accessible to the backend or use
reference discovery. The experimental Browse control falls back to the
browser's native picker: only the selected experimental pattern (up to
64 MiB) is copied into `data/experimental_uploads/` in the runtime root;
blank exports then save alongside that imported copy. Reference datasets
are never transferred through the browser. The service binds to
loopback with same-origin and per-process token checks; this is a single-user
local application, not a public or multi-user web server. Stop it with Ctrl+C.

## Cross-platform native packaging

On the target operating system (Windows, macOS or Linux), install Python
with Tk and the project dependencies:

```bash
python -m pip install -e ./backend -e ./frontend pyinstaller
python build.py --mode both
```

`--mode desktop` or `--mode web` builds just one interface. The default
one-directory packages in `dist/` are ZIP files on Windows/macOS GUI and
tar.gz files on Linux/macOS web. Keep the extracted package together.
For a single executable where supported, pass `--onefile` (not the
windowed macOS .app). Build separately for each OS and CPU architecture;
one executable cannot run on every OS. Reference files remain separate.
The matrix workflow tests the source on Windows, macOS and Linux and
builds native artifacts when it is dispatched manually or a v* tag is pushed.

## Docker (local browser, no display server)

From the checkout root:

```bash
docker build -f deployment/docker/Dockerfile -t pxrd-matcher .
docker run --rm -it -p 127.0.0.1:8765:8765 \
  --mount type=bind,source="$PWD",target=/workspace pxrd-matcher
```

Open http://127.0.0.1:8765. On Windows PowerShell, use
`--mount "type=bind,source=$($PWD.Path),target=/workspace"` instead.
On Linux, if the mounted directory is not writable as the image's
unprivileged user, add `--user "$(id -u):$(id -g)"` before the image
name. Put reference files and experiment files in the mounted checkout's
`data/` directory, or mount additional folders. The container only sees
files mounted into it; to discover host Downloads, explicitly bind the
host Downloads folder into the container home (or copy files to data/).
On Docker Desktop, the CPU and RAM allocated to the Docker VM limit
matching performance; set resource allocations for the workload.
Do not publish the port on all host network interfaces.

## Apptainer / HPC (local browser, no display server)

From the checkout root, on a Linux system with Apptainer and permission
to build images:

```bash
apptainer build pxrd.sif deployment/apptainer/pxrd.def
apptainer run --bind "$PWD:/workspace" pxrd.sif
```

In an allocated SLURM job, the engine detects the CPU allocation. Use
the site's approved SSH port forwarding or remote desktop mechanism
to reach port 8765 on the compute node from your local browser. In that
case computation runs **on the allocated compute node**, not on your
laptop. To use your laptop CPU, run the native application or container
on your laptop instead. Apptainer itself requires a Linux host or VM.
Data, memory-mapped caches, and results persist in the mounted workspace.
Use a fast local SSD or allocated scratch space for large caches.

## Set initial runtime variables

The shared desktop and web defaults live in
[`frontend/src/pxrd_frontend/config/runtime_defaults.py`](frontend/src/pxrd_frontend/config/runtime_defaults.py).
Edit its `INITIAL_MATCH_SETTINGS` and `INITIAL_DESKTOP_SETTINGS` to
change the values shown when the app opens (worker count, scoring settings,
reference filenames, perturbation, exclusion filters, plot axes, and output
paths). `nproc = None` uses the backend's automatic CPU affinity, container quota and SLURM default.
For example, set `"nproc": 8` to start with eight worker processes.
The headless backend's own default MatchConfig remains independent.

For a deployed application, copy `runtime_defaults.example.json` to
`runtime_defaults.json` in the runtime root (next to the executable for
Windows builds). Edit whichever keys you want; omitted keys use the
Python source defaults. Use JSON `null` for automatic worker count or
optional paths. Local overrides are not tracked by Git or bundled into
executables. If the JSON is malformed, the application logs a warning
and uses its built-in defaults. Settings are still editable during use.

## Reference data and portable paths

At startup, the app resolves the composition-enabled PXRD cache. The cache
setting has a **▶** button with the hover tooltip **Find Path in Your Computer**.
Click it to retry the search.

Lookup order:

1. The configured path, absolute or relative to the runtime root.
2. The runtime root's `data/` folder (including extracted subfolders).
3. The user's Downloads folder (including extracted subfolders).
   Only matching files modified within the last 30 days qualify, and
   the newest matching file wins. Common duplicate-download names such
   as `CompositionCukaCache (1).npz` are supported.

The default filename is `CompositionCukaCache.npz`; it is configurable in
the startup settings.
The search uses the configured filename rather than selecting an unrelated
NPZ, does not inspect ZIP archives, and does not scan the rest
of the computer. It respects a redirected Windows Downloads location and
standard Linux XDG Downloads configuration. Explicit paths and files in
`data/` are not restricted by age. When no match is found, the field
displays **Could not find data folder**; enter a valid path, browse with
the ellipsis button, or place the file in `data/` and retry.

The cache must include composition schema version 1: `composition_ids.npy`,
`composition_offsets.npy`, `composition_utf8.npy`, and
`composition_schema_version.npy`. Each structure ID points directly to its
full, unreduced Hill formula; ID 0 denotes unknown chemistry. Element filters
process unique formulas in native code and map the result through integer IDs.
Known-target searches compare full formulas; compositional guesses compare
reduced ratios. Unknown structures remain eligible for diffraction scoring,
but cannot match a chemistry query. Old diffraction-only caches are rejected
with an actionable error. Stale extracted memory maps are rebuilt automatically.
Match-list CSV exports and experimental CSV inputs remain supported.

Relative paths entered into configuration or file fields are resolved
against the repository root, regardless of the launch working directory.
Set the optional `PXRD_PROJECT_ROOT` environment variable to use a different
runtime/data root. In a frozen build, paths are relative to the
executable's directory (or the directory containing a macOS .app bundle). An installed wheel with no checkout or override
uses the launch working directory. The memory-mapped cache defaults to
a sibling of the selected NPZ; CSV/PNG results default to siblings of the
experimental input. Specify other paths in Settings if desired.

## Build a Windows executable

On Windows, from the repository root:

```powershell
py build_exe.py
# Or produce a single executable:
py build_exe.py --onefile
```

The builder finds (or installs) Conda, resolves the component dependency
pins, builds with PyInstaller, and writes artifacts to `dist/`.
The default build produces `dist/PXRD_Cache_Matcher.zip` (share the ZIP
and keep the extracted folder intact). The single-file build produces
`dist/PXRD_Cache_Matcher.exe`. Reference data is not bundled in either
format; provide it separately. Use `--rebuild-env` to recreate the build
environment or `--env-file` to explicitly override versions with a Conda
YAML export. No source copying or Windows-specific text patching is required.

## Understanding progress on large datasets

The progress indicator reports the current stage rather than an estimated
percentage for the entire run. Initial cache extraction reports bytes written;
embedded composition filtering and searches report unique formulas and
structures visited. Scoring reports actual
structures processed even when using one worker and a single range.
First-run Numba compilation and other stages without a measurable total
display an indeterminate indicator and elapsed stage time. The activity log
also receives periodic progress updates. Repeated runs reuse validated
memory maps while decoding full formulas only as needed.

## Resizing the analysis workspace

The browser Workspace uses nearly the full screen width. Drag the vertical
divider between Results & plots and Settings to adjust their relative widths.
Drag the horizontal handle beneath the panels to make both panels taller or
shorter; the page can scroll beyond the viewport. Keyboard users can focus a
divider and use the arrow keys (Shift for larger steps). Double-click a divider
to restore that dimension, or click **Reset layout** to restore both. Panel
sizes are remembered by the local browser, separately from matching defaults.
On narrow screens the panels stack vertically with normal page scrolling.

## Browser frontend development

The browser interface uses a framework-free, strict TypeScript implementation
in `frontend/web_src/` with separate API contracts, settings definitions,
plot renderer, workspace layout controller, and application controller. HTML/CSS and the generated
`app.js` are served from `frontend/src/pxrd_frontend/web/assets/`.
Only the developer build requires Node.js/npm:

```bash
npm ci --prefix frontend
npm run check --prefix frontend
```

The generated JavaScript is checked into the repository so researchers,
Python installations, native executables and container deployments do not
need Node.js. Rebuild it after TypeScript changes. The existing Python
backend, runtime presets, local API and Tkinter interface are unchanged.

An optional real-browser smoke test (requires Python Playwright and Chromium)
uses synthetic data:

```bash
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
```

## Development and testing

Install both packages to run the full regression suite:

```bash
python -m pip install -e ./backend -e ./frontend
python -m unittest discover -s tests -v
```

For headless backend-only development, install only `./backend` and run
`python -m unittest discover -s tests -p "test_monorepo.py" -v` and
`python -m unittest discover -s tests -p "test_reference_discovery.py" -v`.
The regression suite uses small synthetic cache data and isolated temporary
Downloads directories, not research datasets or the computer's actual Downloads.
See [architecture and migration notes](docs/architecture.md).
