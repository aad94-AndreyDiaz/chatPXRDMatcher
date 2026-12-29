"""Build native desktop and/or local-web distributions on the target OS."""
from __future__ import annotations
import argparse
import importlib.util
import platform
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def build(mode: str, onefile: bool, console: bool):
    if importlib.util.find_spec("PyInstaller") is None:
        raise SystemExit("Install PyInstaller in the application environment: python -m pip install pyinstaller")
    if mode == "desktop":
        try:
            import tkinter
        except ImportError as exc:
            raise SystemExit("Desktop build requires a Python installation with Tk support") from exc
    name = f"PXRD_Matcher_{mode}_{platform.system().lower()}_{platform.machine().lower()}"
    dist = ROOT / "dist"
    work = ROOT / "build" / name
    suffix = ".exe" if sys.platform == "win32" else ""
    windowed = mode == "desktop" and not console and sys.platform in {"win32", "darwin"}
    # macOS GUI distribution is a native .app bundle; onefile windowed
    # bundles are brittle, so use an app bundle rather than a self-extractor.
    if onefile and windowed and sys.platform == "darwin":
        raise SystemExit("Use the standard macOS .app bundle (omit --onefile).")
    command = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--name", name, "--distpath", str(dist), "--workpath", str(work),
        "--specpath", str(work),
        "--paths", str(ROOT / "backend/src"), "--paths", str(ROOT / "frontend/src"),
        "--onefile" if onefile else "--onedir",
        "--windowed" if windowed else "--console",
        "--collect-submodules", "numba", "--collect-all", "llvmlite",
    ]
    if mode == "desktop":
        command += ["--hidden-import", "matplotlib.backends.backend_tkagg",
                    "--hidden-import", "PIL._tkinter_finder"]
    else:
        command += ["--add-data", f"{ROOT / 'frontend/src/pxrd_frontend/web/assets'}:pxrd_frontend/web/assets",
                    "--hidden-import", "matplotlib.backends.backend_agg"]
    command.append(str(ROOT / ("run_pxrd.py" if mode == "desktop" else "run_web.py")))
    work.mkdir(parents=True, exist_ok=True)
    subprocess.run(command, cwd=ROOT, check=True)
    if onefile:
        artifact = dist / (name + suffix)
        if not artifact.is_file():
            raise RuntimeError(f"Missing expected artifact: {artifact}")
    elif sys.platform == "darwin" and windowed:
        bundle = dist / (name + ".app")
        if not bundle.is_dir():
            raise RuntimeError(f"Missing expected bundle: {bundle}")
        package = dist / (name + "_release")
        if package.exists():
            shutil.rmtree(package)
        package.mkdir()
        shutil.copytree(bundle, package / bundle.name, symlinks=True)
        _copy_configuration(package)
        # ditto preserves executable modes, symlinks and macOS bundle metadata.
        artifact = dist / (name + ".zip")
        subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(package), str(artifact)], check=True)
    else:
        package = dist / name
        _copy_configuration(package)
        # tar on Unix preserves symbolic links and permissions; ZIP is natural
        # for Windows distribution.
        fmt = "zip" if sys.platform == "win32" else "gztar"
        artifact = Path(shutil.make_archive(str(dist / name), fmt, root_dir=dist, base_dir=name))
    print(f"Created {artifact}", flush=True)


def _copy_configuration(package):
    package.mkdir(parents=True, exist_ok=True)
    (package / "data").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "data/README.md", package / "data/README.md")
    shutil.copy2(ROOT / "runtime_defaults.example.json", package / "runtime_defaults.example.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["desktop", "web", "both"], default="desktop")
    parser.add_argument("--onefile", action="store_true")
    parser.add_argument("--console", action="store_true", help="Show desktop console for diagnostics")
    args = parser.parse_args()
    for mode in ("desktop", "web") if args.mode == "both" else (args.mode,):
        build(mode, args.onefile, args.console)


if __name__ == "__main__":
    main()
