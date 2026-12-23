"""Stages of a headless script: `# %% name` at the start of a line begins one.

After each stage the script's variables are saved. The next run of a script with the same beginning starts
after its last unchanged stage, so an error late in a build of minutes costs only the step that failed.

A saved state counts only while everything it came from is unchanged: the code of its stages (comments aside),
the script's own helper modules and the files it read. What cannot be saved faithfully (an open document, a
file name in WORKDIR, a generator) is named and simply built again: a stale state would be worse than none.

Loaded by path into freecadcmd (headless.WRAPPER): standard library only, no import of this package.
"""

from __future__ import annotations

import ast
import functools
import hashlib
import io
import json
import os
import pickle
import shutil
import sys
import time
import tokenize
import types
from typing import Any

FORMAT = 1
SAVE_AFTER_S = 3.0             # a state is written once this much new work has piled up
MAX_BYTES = 1024 ** 3          # all saved states together
MARK = "# %%"
WRAPPER_NAMES = {"WORKDIR"}    # differ from run to run
WATCHED = (("Part", "read"), ("Mesh", "read"), ("os.path", "exists"), ("os.path", "isfile"))   # see _Inputs
FREECAD_MODULES = ("FreeCAD", "Part", "Mesh", "Sketcher", "MeshPart")


class NotSavable(Exception):
    pass


# ---------- the script as stages

class Stage:
    def __init__(self, name: str) -> None:
        self.name = name
        self.nodes: list[tuple[str, ast.stmt]] = []       # file name for the traceback, statement


def _marks(source: str) -> list[tuple[int, str]]:
    found = []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.COMMENT and tok.start[1] == 0 and tok.string.startswith(MARK):
            found.append((tok.start[0], tok.string[len(MARK):].strip(" []-=") or f"line {tok.start[0]}"))
    return found


def _executed_file(node: ast.stmt) -> str | None:
    """The path in `exec(open("/path/build.py").read())`, the usual way to run a script kept in a file."""
    call = node.value if isinstance(node, ast.Expr) else None
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "exec"
            and len(call.args) == 1):
        return None
    read = call.args[0]
    if not (isinstance(read, ast.Call) and isinstance(read.func, ast.Attribute) and read.func.attr == "read"
            and isinstance(read.func.value, ast.Call)):
        return None
    opened = read.func.value
    if not (isinstance(opened.func, ast.Name) and opened.func.id == "open" and opened.args
            and isinstance(opened.args[0], ast.Constant) and isinstance(opened.args[0].value, str)):
        return None
    path = opened.args[0].value
    return path if os.path.isabs(path) and os.path.isfile(path) else None


def split(source: str, filename: str = "<headless>") -> tuple[list[Stage], bool]:
    """The stages (without empty ones) and whether the script names any."""
    stages, marked = [Stage("start")], False

    def add(text: str, name: str, nested: bool) -> None:
        nonlocal marked
        marks = _marks(text)
        for node in ast.parse(text, name).body:
            while marks and marks[0][0] < node.lineno:
                stages.append(Stage(marks.pop(0)[1]))
                marked = True
            path = None if nested else _executed_file(node)
            if path:
                with open(path, encoding="utf-8") as f:
                    add(f.read(), path, True)
            else:
                stages[-1].nodes.append((name, node))

    add(source, filename, False)
    return [s for s in stages if s.nodes], marked


def has_stages(source: str) -> bool:
    try:
        return split(source)[1]
    except (SyntaxError, ValueError, OSError, tokenize.TokenError):
        return False


# ---------- FreeCAD values that pickle does not know

def _freecad(name: str) -> Any:
    return sys.modules.get(name)


def _new(module: str, kind: str, *args: Any) -> Any:
    __import__(module)
    return getattr(sys.modules[module], kind)(*args)


def _bspline(edge_or_face: Any) -> Any:
    return edge_or_face.Curve if edge_or_face.ShapeType == "Edge" else edge_or_face.Surface


class _Saver(pickle.Pickler):
    def __init__(self, file: Any, folder: str, own: dict[int, str], wrapped: dict[int, tuple[str, str]]) -> None:
        super().__init__(file, protocol=5)
        self.folder, self.own, self.wrapped = folder, own, wrapped
        self.shapes: list[Any] = []
        self.index: dict[int, int] = {}
        self.meshes: list[Any] = []

    def persistent_id(self, obj: Any) -> Any:
        if isinstance(obj, types.ModuleType):
            return ("module", obj.__name__)
        if id(obj) in self.own:
            return ("own", self.own[id(obj)])
        if id(obj) in self.wrapped:
            return ("attr", *self.wrapped[id(obj)])
        part = _freecad("Part")
        if part and isinstance(obj, part.Shape):
            if obj.isNull():
                return ("null",)
            if id(obj) not in self.index:
                self.index[id(obj)] = len(self.shapes)
                self.shapes.append(obj)
            return ("shape", self.index[id(obj)])
        mesh = _freecad("Mesh")
        if mesh and isinstance(obj, mesh.Mesh):
            if id(obj) not in self.index:
                self.index[id(obj)] = len(self.meshes)
                self.meshes.append(obj)
            return ("mesh", self.index[id(obj)])
        if isinstance(obj, (type, types.BuiltinFunctionType)):          # Vector calls itself Base.Vector
            for name in FREECAD_MODULES:
                module = _freecad(name)
                if module and getattr(module, obj.__name__, None) is obj:
                    return ("attr", name, obj.__name__)
        return None

    def reducer_override(self, obj: Any) -> Any:
        app, part = _freecad("FreeCAD"), _freecad("Part")
        kind = type(obj).__name__
        if app:
            if type(obj) is app.Vector:
                return _new, ("FreeCAD", "Vector", obj.x, obj.y, obj.z)
            if type(obj) is app.Rotation:
                return _new, ("FreeCAD", "Rotation", *obj.Q)
            if type(obj) is app.Placement:
                return _new, ("FreeCAD", "Placement", obj.Base, obj.Rotation)
            if type(obj) is app.Matrix:
                return _new, ("FreeCAD", "Matrix", *obj.A)
            if type(obj) is app.BoundBox:
                return _new, ("FreeCAD", "BoundBox", obj.XMin, obj.YMin, obj.ZMin, obj.XMax, obj.YMax, obj.ZMax)
        if part:
            if type(obj) is part.LineSegment:
                return _new, ("Part", "LineSegment", obj.StartPoint, obj.EndPoint)
            if kind in ("BSplineCurve", "BezierCurve", "BSplineSurface", "BezierSurface"):
                return _bspline, (obj.toShape(),)
        if isinstance(obj, types.FunctionType) and obj.__module__ == "__main__":
            raise NotSavable(f"the function {obj.__name__} is not defined at the top level")
        return NotImplemented

    def write_geometry(self) -> None:
        if self.shapes:
            # one compound for all: an edge kept in a list stays an edge of its solid
            both = _freecad("Part").Compound(self.shapes)
            if len(both.childShapes(True, True)) != len(self.shapes):
                raise NotSavable("some shapes")
            both.exportBinary(os.path.join(self.folder, "shapes.bin"))
        for i, m in enumerate(self.meshes):
            m.write(os.path.join(self.folder, f"mesh{i}.bms"))


class _Loader(pickle.Unpickler):
    def __init__(self, file: Any, folder: str, own: dict[str, Any]) -> None:
        super().__init__(file)
        self.folder, self.own = folder, own
        self.shapes: list[Any] | None = None
        self.meshes: dict[int, Any] = {}

    def persistent_load(self, pid: Any) -> Any:
        kind, *rest = pid
        if kind == "module":
            __import__(rest[0])
            return sys.modules[rest[0]]
        if kind == "own":
            return self.own[rest[0]]
        if kind == "attr":
            __import__(rest[0])
            return getattr(sys.modules[rest[0]], rest[1])
        if kind == "mesh":
            if rest[0] not in self.meshes:
                self.meshes[rest[0]] = _new("Mesh", "Mesh", os.path.join(self.folder, f"mesh{rest[0]}.bms"))
            return self.meshes[rest[0]]
        if kind == "null":
            return _new("Part", "Shape")
        if self.shapes is None:
            both = _new("Part", "Shape")
            both.importBinary(os.path.join(self.folder, "shapes.bin"))
            self.shapes = list(both.childShapes(True, True))
        return self.shapes[rest[0]]


# ---------- functions and classes of the script: made again from their code

def _definitions(nodes: list[tuple[str, ast.stmt]]) -> dict[str, tuple[str, ast.stmt]]:
    found: dict[str, tuple[str, ast.stmt]] = {}
    for name, node in nodes:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            found[node.name] = (name, node)
        elif (isinstance(node, ast.Assign) and isinstance(node.value, ast.Lambda) and len(node.targets) == 1
              and isinstance(node.targets[0], ast.Name)):
            found[node.targets[0].id] = (name, node)
    return found


def _plain_class(node: ast.ClassDef) -> bool:
    if node.decorator_list or node.keywords or any(not isinstance(b, ast.Name) for b in node.bases):
        return False
    for item in node.body:
        if isinstance(item, ast.FunctionDef):
            args = item.args
            if any(not isinstance(d, ast.Constant) for d in (*args.defaults, *args.kw_defaults) if d is not None):
                return False
            if any(not (isinstance(d, ast.Name) and d.id in ("staticmethod", "classmethod", "property"))
                   for d in item.decorator_list):
                return False
        elif isinstance(item, ast.Assign):
            if not isinstance(item.value, ast.Constant):
                return False
        elif not (isinstance(item, ast.Pass) or isinstance(item, ast.Expr) and isinstance(item.value, ast.Constant)):
            return False
    return True


def _bare(node: ast.stmt) -> ast.stmt:
    """The definition without defaults and annotations, which need values: the defaults are saved as values."""
    copy: Any = pickle.loads(pickle.dumps(node))
    for sub in ast.walk(copy):
        if isinstance(sub, ast.arg):
            sub.annotation = None
        if isinstance(sub, ast.FunctionDef):
            sub.returns = None
    if not isinstance(copy, ast.ClassDef):
        function: Any = copy.value if isinstance(copy, ast.Assign) else copy
        args = function.args
        for group in (args.defaults, args.kw_defaults):
            for i, d in enumerate(group):
                if d is not None:
                    group[i] = ast.copy_location(ast.Constant(None), d)
    return copy


def _own(space: dict[str, Any], nodes: list[tuple[str, ast.stmt]]) -> dict[str, tuple[str, ast.stmt]]:
    """The script's functions and classes that still are what their last top-level definition made."""
    out = {}
    for name, (file, node) in _definitions(nodes).items():
        obj = space.get(name)
        if isinstance(node, ast.ClassDef):
            if not isinstance(obj, type):
                continue
            if not _plain_class(node):
                raise NotSavable(f"the class {name} (bases, decorators or computed attributes)")
        else:
            if not isinstance(obj, types.FunctionType):
                continue                                   # reassigned, or decorated: saved as a value or refused
            first = node.value.lineno if isinstance(node, ast.Assign) else node.lineno
            if obj.__code__.co_firstlineno != first or getattr(node, "decorator_list", None):
                continue
        out[name] = (file, node)
    return out


# ---------- what a state depends on

def _under(path: str, folders: list[str]) -> bool:
    return any(path == f or path.startswith(f.rstrip(os.sep) + os.sep) for f in folders)


class _Inputs:
    """Files the script's stages read: its own modules, what Python opened, and paths written in the code."""

    def __init__(self, store: str, workdir: str) -> None:
        app = _freecad("FreeCAD")
        home = [app.getHomePath()] if app else []
        self.skip = [os.path.realpath(p) for p in (sys.prefix, sys.base_prefix, os.path.dirname(os.__file__),
                                                   os.path.dirname(os.path.abspath(__file__)), store, *home) if p]
        if workdir:
            self.skip.append(os.path.realpath(workdir))
        self.before = set(sys.modules)
        self.files: set[str] = set()
        self.looked: set[str] = set()                      # asked for with os.path.exists
        self.active = False
        sys.addaudithook(self._hook)
        self.wrapped: dict[int, tuple[str, str]] = {}
        for module, name in WATCHED:                       # read by C++ or only looked for: no audit event
            original = getattr(_freecad(module), name, None)
            if original:
                watched = self._watch(original, self.files if name == "read" else self.looked)
                self.wrapped[id(watched)] = (module, name)
                setattr(sys.modules[module], name, watched)

    def _watch(self, original: Any, seen: set[str]) -> Any:
        @functools.wraps(original)
        def watched(*args: Any, **kwargs: Any) -> Any:
            if self.active and args and isinstance(args[0], (str, os.PathLike)):
                path = os.fspath(args[0])
                if isinstance(path, str):
                    seen.add(path)
            return original(*args, **kwargs)
        return watched

    def found(self) -> dict[str, bool]:
        return {p: os.path.exists(p) for p in map(os.path.abspath, sorted(self.looked))
                if not _under(os.path.realpath(p), self.skip)}

    def _hook(self, event: str, args: Any) -> None:
        if not self.active or event not in ("open", "os.listdir", "os.scandir"):
            return
        path = args[0] if args else None
        if not isinstance(path, (str, os.PathLike)):
            return
        path = os.fspath(path)
        if not isinstance(path, str):
            return
        if event == "open":
            if isinstance(args[1], str) and any(c in args[1] for c in "wax"):
                return
        elif path in sys.path:                             # the import system looks through these
            return
        self.files.add(path)

    def modules(self) -> list[tuple[str, str]]:
        found = []
        for name in set(sys.modules) - self.before:
            file = getattr(sys.modules.get(name), "__file__", None)
            if file and file.endswith(".py") and not _under(os.path.realpath(file), self.skip):
                found.append((name, os.path.realpath(file)))
        return found

    def signatures(self, nodes: list[tuple[str, ast.stmt]]) -> dict[str, list[int]]:
        paths = {p for p in self.files if not p.endswith(".pyc")} | {file for _, file in self.modules()}
        for _, node in nodes:
            for sub in ast.walk(node):
                if (isinstance(sub, ast.Constant) and isinstance(sub.value, str) and len(sub.value) < 1000
                        and "\0" not in sub.value and os.path.isabs(sub.value) and os.path.isfile(sub.value)):
                    paths.add(sub.value)
        out = {}
        for path in paths:
            real = os.path.realpath(path)
            sig = signature(real)
            if sig and not _under(real, self.skip):
                out[real] = sig
        return out


def signature(path: str) -> list[int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [st.st_mtime_ns, 0 if os.path.isdir(path) else st.st_size]


def _hidden_reads(tree: ast.AST) -> str | None:
    """A file read by C++ under a name that is worked out, past WATCHED: its changes would go unnoticed."""
    for sub in ast.walk(tree):
        if not (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)):
            continue
        base = sub.func.value.id if isinstance(sub.func.value, ast.Name) else ""
        name = sub.func.attr
        if not sub.args:
            if name in ("exists", "is_file"):              # pathlib
                return f"{name}() of a path object: use os.path.{'exists' if name == 'exists' else 'isfile'}(…)"
            continue
        if (base, name) in WATCHED:
            continue
        reads = (name in ("read", "importBrep", "importBinary", "openDocument")
                 or (base == "Mesh" and name in ("Mesh", "read"))
                 or (base in ("Import", "ImportGui", "Mesh") and name in ("open", "insert")))
        if reads and not (isinstance(sub.args[0], ast.Constant)):
            return f"{base + '.' if base else ''}{name}(…) with a computed file name"
    return None


def _check(space: dict[str, Any], nodes: list[tuple[str, ast.stmt]], inputs: _Inputs) -> None:
    app = _freecad("FreeCAD")
    if app and app.listDocuments():
        raise NotSavable("a document is open: close it, keep its shapes in variables")
    for _, node in nodes:
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name) and sub.id in WRAPPER_NAMES:
                raise NotSavable(f"{sub.id} is used, which is another folder in every run")
            targets = sub.targets if isinstance(sub, ast.Assign) else [sub.target] if isinstance(
                sub, ast.AugAssign) else []
            for t in targets:
                if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) \
                        and isinstance(space.get(t.value.id), (types.ModuleType, type)):
                    raise NotSavable(f"{t.value.id}.{t.attr} is set")
        hidden = _hidden_reads(node)
        if hidden:
            raise NotSavable(hidden)
    for name, file in inputs.modules():
        try:
            with open(file, encoding="utf-8") as f:
                hidden = _hidden_reads(ast.parse(f.read()))
        except (OSError, SyntaxError, ValueError):
            hidden = "unreadable code"
        if hidden:
            raise NotSavable(f"module {name}: {hidden}")


# ---------- saving and loading

def save(folder: str, space: dict[str, Any], nodes: list[tuple[str, ast.stmt]], inputs: _Inputs) -> None:
    _check(space, nodes, inputs)
    own = _own(space, nodes)
    temp = f"{folder}.{os.getpid()}.tmp"
    shutil.rmtree(temp, ignore_errors=True)
    os.makedirs(temp, mode=0o700)
    try:
        values = {k: v for k, v in space.items() if k not in own and k not in WRAPPER_NAMES
                  and not (k.startswith("__") and k.endswith("__"))}
        functions = {k: (space[k].__defaults__, space[k].__kwdefaults__, dict(space[k].__dict__))
                     for k in own if isinstance(space[k], types.FunctionType)}
        names = {id(space[k]): k for k in own}
        for key, value in values.items():                  # one by one first, to name what does not work
            try:
                _Saver(io.BytesIO(), temp, names, inputs.wrapped).dump(value)
            except Exception as e:  # noqa: BLE001 - any object may refuse in its own way
                raise NotSavable(str(e) if isinstance(e, NotSavable) else
                                 f"{key} ({type(value).__name__})") from e
        with open(os.path.join(temp, "state.pkl"), "wb") as f:
            saver = _Saver(f, temp, names, inputs.wrapped)
            saver.dump({"path": list(sys.path), "values": values, "functions": functions})
        saver.write_geometry()
        with open(os.path.join(temp, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"inputs": inputs.signatures(nodes), "found": inputs.found(), "own": list(own),
                       "path": list(sys.path)}, f)
        shutil.rmtree(folder, ignore_errors=True)
        os.replace(temp, folder)
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def valid(folder: str) -> bool:
    try:
        with open(os.path.join(folder, "meta.json"), encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError):
        return False
    return (all(signature(path) == sig for path, sig in meta["inputs"].items())
            and all(os.path.exists(path) == there for path, there in meta["found"].items()))


def load(folder: str, space: dict[str, Any], nodes: list[tuple[str, ast.stmt]]) -> None:
    with open(os.path.join(folder, "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    sys.path[:] = meta["path"]                             # the helper modules are found again
    definitions = _definitions(nodes)
    for name in meta["own"]:
        file, node = definitions[name]
        exec(compile(ast.Module([_bare(node)], []), file, "exec", dont_inherit=True), space)
    with open(os.path.join(folder, "state.pkl"), "rb") as f:
        state = _Loader(f, folder, {name: space[name] for name in meta["own"]}).load()
    for name, (defaults, kwdefaults, attributes) in state["functions"].items():
        space[name].__defaults__, space[name].__kwdefaults__ = defaults, kwdefaults
        space[name].__dict__.update(attributes)
    space.update(state["values"])
    os.utime(folder)


def prune(store: str, max_bytes: int = MAX_BYTES) -> None:
    """The states used last stay, up to max_bytes."""
    try:
        folders = [e.path for e in os.scandir(store) if e.is_dir()]
    except OSError:
        return
    total = 0
    for folder in sorted(folders, key=os.path.getmtime, reverse=True):
        total += sum(e.stat().st_size for e in os.scandir(folder) if e.is_file())
        if total > max_bytes:
            shutil.rmtree(folder, ignore_errors=True)


# ---------- running

def _say(i: int, name: str, state: str, seconds: float | None = None, **more: Any) -> None:
    info = {"i": i, "name": name, "state": state, **({} if seconds is None else {"s": round(seconds, 1)}), **more}
    print("\nFCB_STAGE=" + json.dumps(info), flush=True)


def _keys(stages: list[Stage]) -> list[str]:
    app = _freecad("FreeCAD")
    digest = hashlib.sha256(repr((FORMAT, sys.version, app.Version()[:4] if app else "")).encode())
    keys = []
    for stage in stages:
        for _, node in stage.nodes:
            digest.update(ast.dump(node).encode())
        digest.update(b"|")
        keys.append(digest.hexdigest()[:32])
    return keys


def run(source: str, ns: dict[str, Any], store: str) -> None:
    """Run the script stage by stage in a fresh `__main__`; ns gives the names to start with and gets _result."""
    stages, _ = split(source)
    keys = _keys(stages)
    os.makedirs(store, mode=0o700, exist_ok=True)
    main = types.ModuleType("__main__")
    space = main.__dict__
    first = {**space, "__builtins__": __builtins__, **{k: v for k, v in ns.items() if not k.startswith("__")}}
    space.update(first)
    sys.modules["__main__"] = main                         # the script's classes are looked up there
    if _freecad("FreeCAD"):
        for name in ("Part", "Mesh"):                      # there to be watched before a helper module uses them
            try:
                __import__(name)
            except ImportError:
                pass
    inputs = _Inputs(store, str(ns.get("WORKDIR") or ""))
    path = list(sys.path)
    done = 0
    for i in range(len(stages), 0, -1):
        folder = os.path.join(store, keys[i - 1])
        if not valid(folder):
            continue
        try:
            load(folder, space, [n for s in stages[:i] for n in s.nodes])
            with open(os.path.join(folder, "meta.json"), encoding="utf-8") as f:
                meta = json.load(f)
            inputs.files.update(meta["inputs"])            # they count for the later states as well
            inputs.looked.update(meta["found"])
            done = i
            break
        except Exception as e:  # noqa: BLE001 - a state that does not load is built again
            print(f"stage state not usable ({type(e).__name__}: {e}); building again")
            sys.path[:] = path
            space.clear()
            space.update(first)
    for i in range(done):
        _say(i, stages[i].name, "reused")
    waiting = 0.0
    try:
        for i in range(done, len(stages)):
            stage = stages[i]
            _say(i, stage.name, "running")
            t0 = time.monotonic()
            inputs.active = True
            try:
                for file, node in stage.nodes:
                    exec(compile(ast.Module([node], []), file, "exec", dont_inherit=True), space)
            except SystemExit:
                _say(i, stage.name, "built", time.monotonic() - t0)
                raise
            except BaseException:
                _say(i, stage.name, "failed", time.monotonic() - t0)
                raise
            finally:
                inputs.active = False
            spent = time.monotonic() - t0
            waiting += spent
            more: dict[str, Any] = {}
            if waiting >= SAVE_AFTER_S:
                try:
                    save(os.path.join(store, keys[i]), space, [n for s in stages[:i + 1] for n in s.nodes], inputs)
                    waiting = 0.0
                except NotSavable as e:
                    more = {"not_saved": str(e)[:200]}
                except Exception as e:  # noqa: BLE001 - saving must never fail the script
                    more = {"not_saved": f"{type(e).__name__}: {e}"[:200]}
            _say(i, stage.name, "built", spent, **more)
    finally:
        ns["_result"] = space.get("_result")
        prune(store)
