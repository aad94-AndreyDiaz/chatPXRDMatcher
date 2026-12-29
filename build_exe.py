#!/usr/bin/env python3
"""
build_exe.py -- one-shot Windows .exe builder for the PXRD Cache Matcher
(conda-based, versions pinned from the frontend/backend dependency files).

Usage (on Windows, from the repository root):
    py build_exe.py                     # folder build + zip (recommended)
    py build_exe.py --onefile           # single .exe (slower startup)
    py build_exe.py --console           # keep a console window for debugging
    py build_exe.py --rebuild-env       # delete and recreate the conda env
    py build_exe.py --env-file my.yml   # optional Conda YML to override dependency versions
    py build_exe.py --no-pause          # don't wait for Enter at the end

Steps (all automatic):
  1. Finds conda (or silently installs Miniforge into ./_build_win/miniforge)
  2. Reads package pins from backend/requirements.txt and frontend/requirements.txt
  3. Creates a project-local conda env from conda-forge with those pins
  4. Uses the portable source entry point and separate package roots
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
ENTRY = "run_pxrd.py"

# Conda names differ from pip for Matplotlib's Tk-enabled base package.
WANTED = ["python", "numpy", "numba", "llvmlite", "matplotlib-base", "tk", "pillow"]
UNPINNED_EXTRAS = ["pyinstaller"]
REQUIREMENT_FILES = ("backend/requirements.txt", "frontend/requirements.txt")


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


def read_pins(src: Path, explicit_yml: Path | None = None) -> dict[str, str]:
    pins = {"python": "3.10", "tk": "8.6.13"}
    for filename in REQUIREMENT_FILES:
        for line in (src / filename).read_text(encoding="utf-8").splitlines():
            matched = re.fullmatch(r"([A-Za-z0-9_.-]+)==([^\s]+)", line.strip())
            if matched:
                name, version = matched.groups()
                name = "matplotlib-base" if name == "matplotlib" else name
                if name in WANTED:
                    pins[name] = version

    if explicit_yml is not None:
        if not explicit_yml.is_file():
            die(f"--env-file not found: {explicit_yml}")
        # Existing cluster exports remain supported as deliberate overrides.
        rx = re.compile(r"^\s*-\s*([A-Za-z0-9_.-]+)(?:==|=)([0-9][^=\s]*)")
        overrides = {}
        for line in explicit_yml.read_text(encoding="utf-8", errors="ignore").splitlines():
            matched = rx.match(line)
            if matched and matched.group(1).lower() in WANTED:
                overrides.setdefault(matched.group(1).lower(), matched.group(2))
        if "python" in overrides:
            overrides["python"] = ".".join(overrides["python"].split(".")[:2])
        pins.update(overrides)

    missing = [package for package in WANTED if package not in pins]
    if missing:
        die("Missing dependency pins: " + ", ".join(missing))
    log("Dependency pins: " + ", ".join(f"{k}={v}" for k, v in pins.items()))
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
    program_data = Path(os.environ.get("ProgramData", str(home)))
    local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
    for root in (home, program_data, local_app, Path(home.anchor)):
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
    required = [ENTRY, ".pxrd-root", *REQUIREMENT_FILES,
                "data/README.md", "runtime_defaults.example.json",
                "backend/src/pxrd_backend/matching/pipeline.py",
                "frontend/src/pxrd_frontend/app/launcher.py"]
    missing = [m for m in required if not (src / m).is_file()]
    if missing:
        die("Missing monorepo source files: " + ", ".join(missing))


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
    ap.add_argument("--src", default=None, help="monorepo root (default: next to this script)")
    args = ap.parse_args()

    src = Path(args.src).resolve() if args.src else Path(__file__).resolve().parent
    build_root = src / "_build_win"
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
        pins = read_pins(src, Path(args.env_file).expanduser().resolve() if args.env_file else None)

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

        # ---- 4. verify dependencies (no staged source patching required) ----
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
            "--paths", src / "backend" / "src",
            "--paths", src / "frontend" / "src",
            "--onefile" if args.onefile else "--onedir",
            "--console" if args.console else "--windowed",
            "--hidden-import", "matplotlib.backends.backend_tkagg",
            "--hidden-import", "PIL._tkinter_finder",
            "--collect-submodules", "numba",
            "--collect-all", "llvmlite",
        ]
        cmd.append(src / ENTRY)

        log("Building executable (several minutes)...")
        in_env(*cmd, cwd=src)

        # ---- 6. package ------------------------------------------------------
        if args.onefile:
            exe = dist / f"{APP_NAME}.exe"
        else:
            exe = dist / APP_NAME / f"{APP_NAME}.exe"
            data_dir = dist / APP_NAME / "data"
            data_dir.mkdir(exist_ok=True)
            shutil.copy2(src / "data" / "README.md", data_dir / "README.md")
            shutil.copy2(src / "runtime_defaults.example.json", dist / APP_NAME / "runtime_defaults.example.json")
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
        print(" 'Composition CSV' to local paths, or place reference files in")
        print(" the data/ directory beside the executable.")
        print(" The app can also find recent references in Downloads.")
        print(" Optional: create runtime_defaults.json beside the executable")
        print(" to change initial settings without rebuilding.")
        print("=" * 68)

    finally:
        if not args.no_pause:
            try:
                input("\nPress Enter to close...")
            except EOFError:
                pass


if __name__ == "__main__":
    main()