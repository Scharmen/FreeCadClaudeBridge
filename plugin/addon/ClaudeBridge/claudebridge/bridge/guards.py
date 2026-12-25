"""Calls that would take FreeCAD down with all open work become ordinary Python errors.

`Part.Arc(p, p, p)`: for three identical points OpenCASCADE reads memory it never set. The same call ends in an
error, a segmentation fault or an abort, by chance (seen: a rounded edge whose radius had shrunk to 0). Two
identical points are harmless, FreeCAD raises an error for them itself.

`Mesh.Mesh((points, facets))` with points that are plain numbers, not App.Vector: FreeCAD skips such points without
a word and then follows the facets into a point list that is empty. That ends in a segmentation fault every time.
The points are turned into vectors first, so the call simply works; numpy arrays work too.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

ARCS = ("Arc", "ArcOfCircle")
SAME = 1e-12


def same_points(args: tuple[Any, ...]) -> bool:
    """Three points, all in one place."""
    if len(args) != 3 or not all(hasattr(p, "x") and hasattr(p, "y") and hasattr(p, "z") for p in args):
        return False
    a = args[0]
    return all(abs(p.x - a.x) <= SAME and abs(p.y - a.y) <= SAME and abs(p.z - a.z) <= SAME for p in args[1:])


def mesh_input(arg: Any, vector: Any) -> Any:
    """The argument of Mesh.Mesh in a form FreeCAD reads safely: (points, facets) with real vectors."""
    if not isinstance(arg, tuple) or len(arg) != 2:
        return arg
    points, facets = (part.tolist() if hasattr(part, "tolist") else part for part in arg)
    if not isinstance(points, (list, tuple)) or not isinstance(facets, (list, tuple)):
        return arg
    if not points and facets:
        raise ValueError("Mesh.Mesh: there are facets but no points. That crashes FreeCAD, so it was not tried.")
    if not all(hasattr(p, "x") for p in points):
        try:
            points = [p if hasattr(p, "x") else vector(*map(float, p)) for p in points]
        except (TypeError, ValueError) as e:
            raise ValueError(f"Mesh.Mesh: every point needs three numbers or an App.Vector ({e}). Other points crash "
                             "FreeCAD, so it was not tried.") from None
    return points, [f.tolist() if hasattr(f, "tolist") else f for f in facets]


class _GuardedMesh(type):
    """Stands in for Mesh.Mesh, see mesh_input()."""

    real: Any
    vector: Any

    def __call__(cls, *args: Any, **kwargs: Any) -> Any:
        if len(args) == 1:
            args = (mesh_input(args[0], cls.vector),)
        return cls.real(*args, **kwargs)

    def __getattr__(cls, name: str) -> Any:
        return getattr(cls.__dict__["real"], name)

    def __instancecheck__(cls, instance: Any) -> bool:
        return isinstance(instance, cls.real)

    def __eq__(cls, other: Any) -> bool:
        return other is cls or other is cls.real

    def __hash__(cls) -> int:
        return hash(cls.real)


class _Guarded(type):
    """Stands in for a Part type: calling checks first, isinstance and == still mean the real type."""

    real: Any

    def __call__(cls, *args: Any, **kwargs: Any) -> Any:
        if same_points(args):
            p = args[0]
            raise ValueError(f"Part.{cls.__name__}: all three points are the same, ({p.x:g}, {p.y:g}, {p.z:g}). An arc "
                             "of zero size can crash FreeCAD, so it was not tried. Leave the arc out where its "
                             "radius is 0.")
        return cls.real(*args, **kwargs)

    def __instancecheck__(cls, instance: Any) -> bool:
        return isinstance(instance, cls.real)

    def __eq__(cls, other: Any) -> bool:
        return other is cls or other is cls.real

    def __hash__(cls) -> int:
        return hash(cls.real)


@contextmanager
def crash_guards(part: Any, mesh: Any = None, vector: Any = None) -> Iterator[None]:
    """While Claude's code runs, `part` and `mesh` (the Part and Mesh modules) check the calls above.
    Everything else, and FreeCAD outside of the call, keeps the original types."""
    saved = {name: getattr(part, name) for name in ARCS if hasattr(part, name)}
    real_mesh = getattr(mesh, "Mesh", None)
    try:
        if real_mesh is not None and not isinstance(real_mesh, _GuardedMesh):
            mesh.Mesh = _GuardedMesh("Mesh", (), {"real": real_mesh, "vector": vector,
                                                  "__doc__": getattr(real_mesh, "__doc__", None)})
        for name, real in saved.items():
            real = real.real if isinstance(real, _Guarded) else real
            setattr(part, name, _Guarded(name, (), {"real": real, "__doc__": getattr(real, "__doc__", None)}))
        yield
    finally:
        for name, real in saved.items():
            setattr(part, name, real)
        if real_mesh is not None:
            mesh.Mesh = real_mesh
