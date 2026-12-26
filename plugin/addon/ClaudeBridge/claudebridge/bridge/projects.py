"""One folder per model: the model file, its exports, its 3D-print kit and its reference pictures.

    <root>/<Name>/<Name>.FCStd
                  exports/      STL, 3MF, STEP, … from export
                  print/        the kit from the 3D print button
                  references/   pictures the model is built from

The root is a preference (default ~/Documents/FreeCAD Projects). A model that already lives in a folder of
its own keeps it; one saved loose in the home, Documents, Desktop or Downloads folder gets a project folder
under the root for its new files. Standard library only, no FreeCAD: unit-tested.
"""

from __future__ import annotations

import os
import re

PARAM = "ProjectsFolder"
SUBFOLDERS = {"export": "exports", "print": "print", "reference": "references"}


def default_root(home: str = "") -> str:
    return os.path.join(home or os.path.expanduser("~"), "Documents", "FreeCAD Projects")


def folder_name(label: str) -> str:
    """A folder and file name that works on every system."""
    name = re.sub(r'[\\/:*?"<>|]+', "_", (label or "").strip()).strip(" .")
    return name[:80] or "Model"


def _loose(folder: str, root: str, home: str) -> bool:
    norm = os.path.normcase(os.path.normpath(folder))
    shared = [home] + [os.path.join(home, d) for d in ("Documents", "Desktop", "Downloads")] + [root]
    return norm in {os.path.normcase(os.path.normpath(d)) for d in shared}


def project_folder(file: str, label: str, root: str, home: str = "") -> str:
    """The folder a model's files belong in."""
    home = home or os.path.expanduser("~")
    if file:
        folder = os.path.dirname(file)
        if not _loose(folder, root, home):
            return folder
        label = label or os.path.splitext(os.path.basename(file))[0]
    return os.path.join(root, folder_name(label))


def model_path(folder: str, label: str) -> str:
    return os.path.join(folder, folder_name(label) + ".FCStd")


def place(path: str, kind: str, folder: str) -> str:
    """Where a file goes: a bare name (no folder) lands in the project folder, exports in exports/; a
    relative path counts from the project folder (FreeCAD's working directory is anywhere); an absolute
    path is the user's choice and stays."""
    path = os.path.expanduser(str(path))
    if os.path.isabs(path):
        return os.path.abspath(path)
    if os.path.dirname(path):
        return os.path.join(folder, path)
    if kind == "save":
        return os.path.join(folder, path if path.lower().endswith(".fcstd") else path + ".FCStd")
    return os.path.join(folder, SUBFOLDERS.get(kind, ""), path)


FILE_TYPES = ("fcstd", "step", "stp", "iges", "igs", "brep", "stl", "3mf", "obj", "ply", "amf", "dxf", "svg", "pdf",
              "png", "jpg", "jpeg", "gcode", "bgcode", "zip")
SKIP_FOLDERS = {"vorschau", "node_modules", "__pycache__"}       # "vorschau": the print guide's preview pictures


def files(folder: str, limit: int = 200) -> list[str]:
    """What a model's folder holds for the user (models, exports, pictures), newest first."""
    found: list[tuple[float, str]] = []
    for where, folders, names in os.walk(folder):
        deep = os.path.relpath(where, folder).count(os.sep) >= 4
        folders[:] = [] if deep else [d for d in folders if not d.startswith(".") and d not in SKIP_FOLDERS]
        for name in names:
            if name.startswith(".") or name.rpartition(".")[2].lower() not in FILE_TYPES:
                continue
            path = os.path.join(where, name)
            try:
                found.append((os.path.getmtime(path), path))
            except OSError:
                continue
        if len(found) > 5000:
            break
    return [p for _, p in sorted(found, reverse=True)[:limit]]


def free_name(folder: str, label: str, ext: str) -> str:
    """A path in `folder` that does not exist yet: "Car.3mf", then "Car (2).3mf"."""
    base, n = folder_name(label), 1
    while True:
        path = os.path.join(folder, base + (f" ({n})" if n > 1 else "") + ext)
        if not os.path.exists(path):
            return path
        n += 1


def context(file: str, label: str, root: str, home: str = "") -> str:
    """For Claude's context line: where this model's files go."""
    folder = project_folder(file, label, root, home)
    rules = "exports/ for STL, 3MF, STEP; references/ for pictures"
    if not file and re.fullmatch(r"Unnamed\d*", label or "Unnamed"):
        return (f"Not saved yet and without a name: give the model a short, fitting name (doc.Label) and save it as "
                f"{os.path.join(root, '<name>', '<name>.FCStd')}; {rules}")
    if not file:
        return f"Not saved yet: save it as {model_path(folder, label)}; {rules}"
    if os.path.dirname(file) != folder:
        return (f"Saved loose; its project folder is {folder} (new files there: {rules}; ask before moving the "
                "model)")
    return f"Project folder {folder}: {rules}"
