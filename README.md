# chatPXRDMatcher

A desktop PXRD cache matcher for identifying candidate crystal structures
from experimental powder X-ray diffraction patterns. The Tkinter frontend
runs a local, Numba-accelerated multiprocessing backend; no server or network
connection is needed for matching.

## Repository layout

```text
chatPXRDMatcher/
├── frontend/
│   ├── pyproject.toml
│   ├── requirements.txt
│   └── src/pxrd_frontend/
│       ├── app/         # launcher, application window, worker coordination
│       ├── config/      # initial desktop runtime settings
│       ├── components/  # reusable hover tooltip
│       ├── views/       # settings, results/plots, help
│       └── services/    # figure export and reference-file search
├── backend/
│   ├── pyproject.toml
│   ├── requirements.txt
│   └── src/pxrd_backend/
│       ├── config/      # settings, validation, portable paths
│       ├── chemistry/   # element parsing, formulas, composition lookup
│       ├── data/        # experimental patterns, cache, reference discovery
│       ├── matching/    # orchestration, scoring kernels, worker pool
│       └── reporting/   # headless ranked CSV reports
├── data/                # local reference files; ignored by Git
├── docs/                # architecture and migration notes
├── scripts/             # cluster/Linux launcher
├── tests/               # portable paths and synthetic matching regression
├── runtime_defaults.example.json # optional deployment configuration
├── run_pxrd.py          # source entry point
└── build_exe.py         # Windows distribution builder
```

Frontend imports backend. Backend never imports the frontend, Tkinter,
or Matplotlib, and can be installed and tested independently.

## Run the application

Python 3.10+ and Tk are required. From the repository root, using a virtual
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

## Set initial runtime variables

The desktop defaults live in
[`frontend/src/pxrd_frontend/config/runtime_defaults.py`](frontend/src/pxrd_frontend/config/runtime_defaults.py).
Edit its `INITIAL_MATCH_SETTINGS` and `INITIAL_DESKTOP_SETTINGS` to
change the values shown when the app opens (worker count, scoring settings,
reference filenames, perturbation, exclusion filters, plot axes, and output
paths). `nproc = None` uses the backend's automatic CPU/SLURM default.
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

At startup, the app resolves the PXRD cache and composition CSV
independently. Both file settings have a **▶** button with the hover
tooltip **Find Path in Your Computer**. Click it to retry the lookup
for just that field.

Lookup order:

1. The configured path, absolute or relative to the runtime root.
2. The runtime root's `data/` folder (including extracted subfolders).
3. The user's Downloads folder (including extracted subfolders).
   Only matching files modified within the last 30 days qualify, and
   the newest matching file wins. Common duplicate-download names such
   as `smallCukaCache (1).npz` are supported.

The default filenames are `smallCukaCache.npz` and
`cif_composition_list.csv`; they are configurable in the startup settings.
The search uses the configured filename rather than selecting an unrelated
NPZ or CSV, does not inspect ZIP archives, and does not scan the rest
of the computer. It respects a redirected Windows Downloads location and
standard Linux XDG Downloads configuration. Explicit paths and files in
`data/` are not restricted by age. When no match is found, the field
displays **Could not find data folder**; enter a valid path, browse with
the ellipsis button, or place the file in `data/` and retry. The composition
CSV may be left blank if chemistry lookup is not required.

Relative paths entered into configuration or file fields are resolved
against the repository root, regardless of the launch working directory.
Set the optional `PXRD_PROJECT_ROOT` environment variable to use a different
runtime/data root. In a frozen Windows build, paths are relative to the
executable's directory. An installed wheel with no checkout or override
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
