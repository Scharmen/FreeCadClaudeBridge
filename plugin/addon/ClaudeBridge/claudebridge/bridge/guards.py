"""Calls that would take FreeCAD down with all open work become ordinary Python errors.

`Part.Arc(p, p, p)`: for three identical points OpenCASCADE reads memory it never set. The same call ends in an
error, a segmentation fault or an abort, by chance (seen: a rounded edge whose radius had shrunk to 0). Two
identical points are harmless, FreeCAD raises an error for them itself.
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
def crash_guards(part: Any) -> Iterator[None]:
    """While Claude's code runs, `part` (the Part module) checks the calls above. Everything else, and FreeCAD
    outside of the call, keeps the original types."""
    saved = {name: getattr(part, name) for name in ARCS if hasattr(part, name)}
    try:
        for name, real in saved.items():
            real = real.real if isinstance(real, _Guarded) else real
            setattr(part, name, _Guarded(name, (), {"real": real, "__doc__": getattr(real, "__doc__", None)}))
        yield
    finally:
        for name, real in saved.items():
            setattr(part, name, real)
