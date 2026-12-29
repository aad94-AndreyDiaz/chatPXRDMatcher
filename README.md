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
│       ├── views/       # settings, results/plots, help
│       └── services/    # figure export and UI save actions
├── backend/
│   ├── pyproject.toml
│   ├── requirements.txt
│   └── src/pxrd_backend/
│       ├── config/      # settings, validation, portable paths
│       ├── chemistry/   # element parsing, formulas, composition lookup
│       ├── data/        # experimental patterns and memory-mapped cache
│       ├── matching/    # orchestration, scoring kernels, worker pool
│       └── reporting/   # headless ranked CSV reports
├── data/                # local reference files; ignored by Git
├── docs/                # architecture and migration notes
├── scripts/             # cluster/Linux launcher
├── tests/               # portable paths and synthetic matching regression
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

## Reference data and portable paths

Put `smallCukaCache.npz` and `cif_composition_list.csv` in `data/`, or
select their existing locations in Settings. Large files do not need to be
copied into the repository; symlinks or absolute paths work as well.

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

Install only the backend for headless use:

```bash
python -m pip install -e ./backend
python -m unittest discover -s tests -v
```

The regression suite uses small synthetic cache data, not research datasets.
See [architecture and migration notes](docs/architecture.md).
