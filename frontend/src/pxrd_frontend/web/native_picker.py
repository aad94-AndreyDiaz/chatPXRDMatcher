"""Native file dialogs for the local browser service.

Only the selected pathname crosses the local HTTP connection. In particular,
reference data is never read into the browser or copied to another directory.
"""
from __future__ import annotations

import importlib.util
import multiprocessing
import os
from pathlib import Path
import shutil
import subprocess
import sys

from pxrd_backend.config.paths import project_root, resolve_project_path


FILE_TYPES = {
    "experimental": ("Select experimental diffraction pattern", "Diffraction patterns", (".xy", ".dat", ".csv", ".txt")),
    "cache": ("Select PXRD cache", "PXRD cache", (".npz",)),
    "composition": ("Select composition list", "Composition CSV", (".csv",)),
}


def _tk_available():
    return (importlib.util.find_spec("tkinter") is not None and
            importlib.util.find_spec("_tkinter") is not None)


def _linux_dialog():
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    names = ("kdialog", "zenity") if "kde" in desktop else ("zenity", "kdialog")
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return None
    return next((path for name in names if (path := shutil.which(name))), None)


def native_picker_available():
    if sys.platform.startswith("linux"):
        # Tk can use X11; prefer the desktop's GTK/KDE dialog where present.
        return bool(_linux_dialog() or (os.environ.get("DISPLAY") and _tk_available()))
    return _tk_available()


def _initial_location(current):
    if current.strip():
        try:
            path = resolve_project_path(current)
            if path.is_dir():
                return str(path), ""
            if path.parent.is_dir():
                return str(path.parent), path.name if path.is_file() else ""
        except (ValueError, OSError):
            pass
    downloads = Path.home() / "Downloads"
    return str(downloads if downloads.is_dir() else project_root()), ""


def _display_dialog(kind, directory, filename):
    title, label, extensions = FILE_TYPES[kind]
    patterns = tuple(f"*{ext}" for ext in extensions + tuple(ext.upper() for ext in extensions))
    executable = _linux_dialog() if sys.platform.startswith("linux") else None
    if executable:
        location = str(Path(directory) / filename) if filename else directory + os.sep
        pattern_text = " ".join(patterns)
        if Path(executable).name == "kdialog":
            command = [executable, "--title", title, "--getopenfilename",
                       location, f"{pattern_text}|{label}"]
        else:
            command = [executable, "--file-selection", f"--title={title}",
                       f"--filename={location}", f"--file-filter={label} | {pattern_text}"]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode == 0:
            return result.stdout.removesuffix("\n")
        if result.returncode == 1 and not any(phrase in result.stderr.lower() for phrase in ("cannot open display", "failed to open display", "could not connect to display")):
            return ""
        # A tool may be installed but not usable in the active desktop session.
        # Fall back to Tk where available.
    from tkinter import Tk, TclError, filedialog
    root = Tk()
    try:
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except TclError:
            pass
        return filedialog.askopenfilename(
            parent=root, title=title, initialdir=directory, initialfile=filename,
            filetypes=[(label, patterns)],
        )
    finally:
        root.destroy()


def _picker_worker(sender, kind, directory, filename):
    # Tk/Aqua requires its event loop on the main thread. A separate spawned
    # process keeps GUI work off the HTTP thread and also supports frozen builds.
    try:
        sender.send({"path": _display_dialog(kind, directory, filename) or None})
    except Exception as exc:
        sender.send({"error": f"Could not open the operating system file picker: {exc}"})
    finally:
        sender.close()


def choose_file(kind, current):
    if not isinstance(kind, str) or kind not in FILE_TYPES:
        raise ValueError("Unknown file type")
    if not isinstance(current, str):
        raise ValueError("Current path must be text")
    if not native_picker_available():
        raise RuntimeError("No graphical desktop is available to the local matching service. Enter the file path directly.")
    directory, filename = _initial_location(current)
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    worker = context.Process(target=_picker_worker, args=(sender, kind, directory, filename), daemon=True)
    try:
        worker.start()
        sender.close()
        try:
            response = receiver.recv()
        except EOFError as exc:
            raise RuntimeError("The operating system file picker closed unexpectedly.") from exc
    finally:
        sender.close()
        receiver.close()
        if worker.pid is not None:
            worker.join()
            worker.close()
    if "error" in response:
        raise RuntimeError(response["error"])
    selected = response["path"]
    if not selected:
        return {"path": None}
    path = Path(selected).resolve()
    if not path.is_file():
        raise ValueError("Selected file no longer exists")
    if path.suffix.lower() not in FILE_TYPES[kind][2]:
        raise ValueError(f"Select a supported {FILE_TYPES[kind][1]} file")
    return {"path": str(path)}
