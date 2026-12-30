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
UNNAMED = re.compile(r"Unnamed\d*")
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


EXPORT_TYPES = ("3mf", "stl", "step", "stp", "iges", "igs", "brep", "obj", "ply", "amf", "dxf")
TOGETHER = 600.0       # seconds: files written this close to each other are one export
AFTER_EXPORT = 60.0    # seconds: the chat saves the model right after an answer, also after one that only exported


def changed(path: str) -> float:
    """When a file was last written; 0 if there is none."""
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def latest_exports(folder: str, model: str, label: str, root: str) -> list[str]:
    """The newest print or CAD files of a model: all files of the last export, a 3MF standing for its STL."""
    if not model and (UNNAMED.fullmatch(label or "Unnamed") or _has_other_models(folder, "")):
        return []                        # not saved yet, and the folder of its name belongs to another model
    refs = os.path.join(folder, SUBFOLDERS["reference"]) + os.sep
    found = [p for p in files(folder, 5000)
             if p.rpartition(".")[2].lower() in EXPORT_TYPES and not p.startswith(refs)]
    inside = os.path.normcase(os.path.abspath(folder)).startswith(
        os.path.normcase(os.path.join(os.path.abspath(root), "")))
    if not inside and _has_other_models(folder, model):          # a shared folder: only what carries the name
        names = tuple({folder_name(n).lower() for n in (label, os.path.splitext(os.path.basename(model))[0]) if n})
        found = [p for p in found if os.path.basename(p).lower().startswith(names)]
    if not found:
        return []
    times = {p: changed(p) for p in found}
    newest = max(times.values())
    last = [p for p in found if newest - times[p] <= TOGETHER]
    printable = [p for p in last if p.lower().endswith(".3mf")]
    if printable:
        # a folder inside print/ is one kit, however long making it took
        kit = os.path.dirname(max(printable, key=times.__getitem__))
        prints = os.path.join(folder, SUBFOLDERS["print"]) + os.sep
        more = [p for p in found if kit.startswith(prints) and os.path.dirname(p) == kit
                and p.lower().endswith(".3mf")]
        last = list({*printable, *more})
    return sorted(last, key=lambda p: (os.path.dirname(p).lower(), os.path.basename(p).lower()))


def _has_other_models(folder: str, model: str) -> bool:
    try:
        names = os.listdir(folder)
    except OSError:
        return False
    own = os.path.basename(model).lower()
    return any(n.lower().endswith(".fcstd") and n.lower() != own for n in names)


def older(exports: list[str], model: str) -> bool:
    """Whether the model was saved after these files were made, so they may not show its last changes."""
    made = [t for t in map(changed, exports) if t]
    return bool(made) and changed(model) - min(made) > AFTER_EXPORT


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
    if not file and UNNAMED.fullmatch(label or "Unnamed"):
        return (f"Not saved yet and without a name: give the model a short, fitting name (doc.Label) and save it as "
                f"{os.path.join(root, '<name>', '<name>.FCStd')}; {rules}")
    if not file:
        return f"Not saved yet: save it as {model_path(folder, label)}; {rules}"
    if os.path.dirname(file) != folder:
        return (f"Saved loose; its project folder is {folder} (new files there: {rules}; ask before moving the "
                "model)")
    return f"Project folder {folder}: {rules}"
