#!/usr/bin/env python3
"""
build_exe.py -- one-shot Windows .exe builder for the PXRD Cache Matcher
(conda-based, versions pinned from your NewDiffractGPT01 YML).

Usage (on Windows, from the folder containing the pxrd_*.py files):
    py build_exe.py                     # folder build + zip (recommended)
    py build_exe.py --onefile           # single .exe (slower startup)
    py build_exe.py --console           # keep a console window for debugging
    py build_exe.py --rebuild-env       # delete and recreate the conda env
    py build_exe.py --env-file my.yml   # explicit YML to take versions from
    py build_exe.py --no-pause          # don't wait for Enter at the end

Steps (all automatic):
  1. Finds conda (or silently installs Miniforge into ./_build_win/miniforge)
  2. Reads the versions of the packages the app needs out of your cluster YML
  3. Creates a project-local conda env from conda-forge with those pins
  4. Stages + patches a COPY of the sources for Windows
     (fork -> spawn, multiprocessing.freeze_support())
  5. Runs PyInstaller in the env and zips the result
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

APP_NAME = "PXRD_Cache_Matcher"
ENTRY = "pxrd_gui.py"

MODULES = [
    "pxrd_gui.py",
    "pxrd_app.py",
    "pxrd_cache.py",
    "pxrd_composition.py",
    "pxrd_config.py",
    "pxrd_elements.py",
    "pxrd_gui_export.py",
    "pxrd_gui_help.py",
    "pxrd_gui_results.py",
    "pxrd_gui_settings.py",
    "pxrd_parsing.py",
    "pxrd_pipeline.py",
    "pxrd_scoring.py",
]

# Only the packages the app actually imports (plus their direct native deps).
# Versions come from the YML; these are the fallbacks (taken from your
# NewDiffractGPT01 export) if no YML is found.
WANTED = ["python", "numpy", "numba", "llvmlite", "matplotlib-base", "tk", "pillow"]
FALLBACK_PINS = {
    "python": "3.10",
    "numpy": "2.2.6",
    "numba": "0.64.0",
    "llvmlite": "0.46.0",
    "matplotlib-base": "3.10.3",
    "tk": "8.6.13",
    "pillow": "11.2.1",
}
UNPINNED_EXTRAS = ["pyinstaller"]  # build tool, not in your YML

MINIFORGE_URL = (
    "https://github.com/conda-forge/miniforge/releases/latest/download/"
    "Miniforge3-Windows-x86_64.exe"
)


def log(msg: str) -> None:
    print(f"[build] {msg}", flush=True)


def die(msg: str) -> None:
    print(f"\n[build] ERROR: {msg}\n", flush=True)
    raise SystemExit(1)


def run_ok(cmd, cwd=None) -> bool:
    log("$ " + " ".join(str(c) for c in cmd))
    return subprocess.run([str(c) for c in cmd], cwd=cwd).returncode == 0


def run(cmd, cwd=None) -> None:
    if not run_ok(cmd, cwd=cwd):
        die("Command failed (see output above).")


def patch_file(path: Path, old: str, new: str, label: str) -> None:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    if new in text:
        log(f"Patch already present: {label}")
        return
    if old not in text:
        die(f"Could not apply patch '{label}' -- expected text not found in {path.name}.")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    log(f"Patched: {label}")


# ------------------------------------------------------------ YML pins ----

def find_env_yml(src: Path, explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            die(f"--env-file not found: {p}")
        return p
    for pattern in ("NewDiffractGPT01*.yml", "NewDiffractGPT01*.yaml", "*.yml", "*.yaml"):
        for p in sorted(src.glob(pattern)):
            try:
                if "dependencies:" in p.read_text(encoding="utf-8", errors="ignore"):
                    return p
            except OSError:
                continue
    return None


def read_pins(yml: Path | None) -> dict[str, str]:
    pins = dict(FALLBACK_PINS)
    if yml is None:
        log("No env YML found next to the script -- using built-in pins from NewDiffractGPT01.")
        return pins

    found: dict[str, str] = {}
    # conda lines:  "  - numpy=2.2.6=py310hefbff90_0"   pip lines: "      - pillow==11.2.1"
    rx = re.compile(r"^\s*-\s*([A-Za-z0-9_.\-]+)(?:==|=)([0-9][^=\s]*)")
    for line in yml.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = rx.match(line)
        if not m:
            continue
        name, ver = m.group(1).lower(), m.group(2)
        if name in WANTED:
            found.setdefault(name, ver)  # conda section comes first and wins

    if "python" in found:  # keep only major.minor, patch builds vary per platform
        found["python"] = ".".join(found["python"].split(".")[:2])
    pins.update(found)
    log(f"Pinned from {yml.name}: " + ", ".join(f"{k}={v}" for k, v in pins.items()))
    return pins


def specs_from(pins: dict[str, str], pinned: bool) -> list[str]:
    specs = []
    for name in WANTED:
        if name == "python":
            specs.append(f"python={pins[name]}")  # always keep the Python minor
        elif pinned:
            specs.append(f"{name}={pins[name]}")
        else:
            specs.append(name)
    return specs + UNPINNED_EXTRAS


# ---------------------------------------------------------------- conda ----

def find_conda() -> Path | None:
    candidates: list[Path] = []
    env_exe = os.environ.get("CONDA_EXE")
    if env_exe:
        candidates.append(Path(env_exe))
    for name in ("conda.exe", "conda"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))

    home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    program_data = Path(os.environ.get("ProgramData", r"C:\ProgramData"))
    local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
    for root in (home, program_data, local_app, Path("C:/")):
        for distro in ("miniforge3", "mambaforge", "miniconda3", "anaconda3", "Miniconda3", "Anaconda3"):
            candidates.append(root / distro / "Scripts" / "conda.exe")

    for c in candidates:
        if c.is_file():
            if c.suffix.lower() == ".bat":
                exe = c.parent.parent / "Scripts" / "conda.exe"
                if exe.is_file():
                    return exe
            return c
    return None


def install_miniforge(build_root: Path) -> Path:
    target = build_root / "miniforge"
    conda = target / "Scripts" / "conda.exe"
    if conda.is_file():
        return conda

    installer = build_root / "Miniforge3-Windows-x86_64.exe"
    build_root.mkdir(parents=True, exist_ok=True)
    log("conda not found -- downloading Miniforge (~90 MB)...")
    try:
        urllib.request.urlretrieve(MINIFORGE_URL, installer)
    except Exception as exc:  # noqa: BLE001
        die(
            f"Could not download Miniforge ({exc}). Install Miniforge or Miniconda "
            "manually from https://conda-forge.org/download/ and re-run."
        )

    log(f"Installing Miniforge silently to {target} (about a minute)...")
    run([installer, "/InstallationType=JustMe", "/RegisterPython=0",
         "/AddToPath=0", "/S", f"/D={target}"])
    if not conda.is_file():
        die("Miniforge installer finished but conda.exe was not found.")
    return conda


# ----------------------------------------------------------------- main ----

def preflight(src: Path) -> None:
    if sys.platform != "win32":
        die(
            "This script builds a WINDOWS executable and must be run on Windows "
            "(PyInstaller cannot cross-compile). Copy the project folder and this "
            "script to a Windows machine and run it there."
        )
    missing = [m for m in MODULES if not (src / m).is_file()]
    if missing:
        die("Missing source files next to this script: " + ", ".join(missing))


CHECK_SCRIPT = (
    "import numpy, numba, llvmlite, matplotlib, tkinter\n"
    "print('imports OK: numpy', numpy.__version__, '| numba', numba.__version__,\n"
    "      '| llvmlite', llvmlite.__version__, '| matplotlib', matplotlib.__version__)\n"
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--onefile", action="store_true", help="single .exe instead of a folder")
    ap.add_argument("--console", action="store_true", help="show a console window (debugging)")
    ap.add_argument("--rebuild-env", action="store_true", help="delete and recreate the conda env")
    ap.add_argument("--env-file", default=None, help="conda env YML to take package versions from")
    ap.add_argument("--no-pause", action="store_true", help="do not wait for Enter at the end")
    ap.add_argument("--src", default=None, help="folder with the pxrd_*.py files (default: next to this script)")
    args = ap.parse_args()

    src = Path(args.src).resolve() if args.src else Path(__file__).resolve().parent
    build_root = src / "_build_win"
    stage = build_root / "stage"
    env_dir = build_root / "conda_env"
    work = build_root / "pyi_work"
    dist = src / "dist"

    t0 = time.time()
    try:
        preflight(src)

        # ---- 1. conda --------------------------------------------------------
        conda = find_conda() or install_miniforge(build_root)
        log(f"Using conda: {conda}")

        # ---- 2. versions from the cluster YML --------------------------------
        pins = read_pins(find_env_yml(src, args.env_file))

        # ---- 3. conda env ----------------------------------------------------
        if args.rebuild_env and env_dir.exists():
            log("Removing existing conda env...")
            shutil.rmtree(env_dir, ignore_errors=True)

        if not (env_dir / "python.exe").exists():
            build_root.mkdir(parents=True, exist_ok=True)
            base = [conda, "create", "-y", "-p", env_dir,
                    "--override-channels", "-c", "conda-forge"]

            log("Creating conda env with pinned versions (first run takes a few minutes)...")
            if not run_ok([*base, *specs_from(pins, pinned=True)]):
                log("Exact pins could not be solved on Windows -- retrying with loosened pins...")
                shutil.rmtree(env_dir, ignore_errors=True)
                run([*base, *specs_from(pins, pinned=False)])
        else:
            log("Reusing existing conda env (use --rebuild-env to recreate).")

        def in_env(*cmd, cwd=None) -> None:
            run([conda, "run", "--no-capture-output", "-p", env_dir, *cmd], cwd=cwd)

        # ---- 4. stage + patch ------------------------------------------------
        log("Staging source files...")
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir(parents=True)
        for m in MODULES:
            shutil.copy2(src / m, stage / m)

        patch_file(
            stage / "pxrd_pipeline.py",
            'get_context("fork")',
            'get_context("spawn")',
            "multiprocessing fork -> spawn (Windows has no fork)",
        )
        patch_file(
            stage / ENTRY,
            'if __name__ == "__main__":\n    main()',
            'if __name__ == "__main__":\n'
            "    import multiprocessing\n"
            "    multiprocessing.freeze_support()\n"
            "    main()",
            "multiprocessing.freeze_support() for frozen exe",
        )

        (build_root / "check_imports.py").write_text(CHECK_SCRIPT, encoding="utf-8")
        in_env("python", build_root / "check_imports.py")

        # ---- 5. PyInstaller --------------------------------------------------
        for p in (work, dist / APP_NAME, dist / f"{APP_NAME}.exe"):
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            elif p.exists():
                p.unlink()

        cmd = [
            "python", "-m", "PyInstaller",
            "--noconfirm", "--clean",
            "--name", APP_NAME,
            "--distpath", dist,
            "--workpath", work,
            "--specpath", build_root,
            "--onefile" if args.onefile else "--onedir",
            "--console" if args.console else "--windowed",
            "--hidden-import", "matplotlib.backends.backend_tkagg",
            "--hidden-import", "PIL._tkinter_finder",
            "--collect-submodules", "numba",
            "--collect-all", "llvmlite",
        ]
        for m in MODULES:
            cmd += ["--hidden-import", m[:-3]]
        cmd.append(ENTRY)

        log("Building executable (several minutes)...")
        in_env(*cmd, cwd=stage)

        # ---- 6. package ------------------------------------------------------
        if args.onefile:
            exe = dist / f"{APP_NAME}.exe"
        else:
            exe = dist / APP_NAME / f"{APP_NAME}.exe"
            log("Zipping folder build...")
            shutil.make_archive(str(dist / APP_NAME), "zip", root_dir=dist, base_dir=APP_NAME)

        if not exe.exists():
            die(f"Build finished but {exe} was not produced.")

        print("\n" + "=" * 68)
        print(f" SUCCESS in {time.time() - t0:,.0f} s")
        print(f" Executable : {exe}")
        if not args.onefile:
            print(f" Shareable  : {dist / (APP_NAME + '.zip')}")
            print(" (keep the whole folder together; run the .exe inside it)")
        print("=" * 68)
        print(" Before first use: in Settings, set 'Cache file (.npz)' and")
        print(" 'Composition CSV' to paths on THIS machine -- the defaults point")
        print(" to /project/tyson/... on the cluster.")
        print("=" * 68)

    finally:
        if not args.no_pause:
            try:
                input("\nPress Enter to close...")
            except EOFError:
                pass


if __name__ == "__main__":
    main()