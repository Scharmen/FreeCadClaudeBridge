# ruff: noqa: E501
"""Which parts print as one piece: touching parts of one colour, thin parts into their neighbour."""

from __future__ import annotations

import math
from typing import Any

import FreeCAD as App
import MeshPart
import Part

from .common import TOUCH, Geo, Item, Piece, V, _bbox_near, _say


def _touching(a: Geo, b: Geo) -> bool:
    if not _bbox_near(a.box, b.box, TOUCH):
        return False
    if a.shape is None or b.shape is None:
        return True
    small, big = (a, b) if a.box.DiagonalLength <= b.box.DiagonalLength else (b, a)
    reach = TOUCH + big.box.DiagonalLength / 4000
    box = big.box
    if any(big.surface.near(p, reach) for p in small.surface.samples(400)
           if box.XMin - reach <= p[0] <= box.XMax + reach and box.YMin - reach <= p[1] <= box.YMax + reach
           and box.ZMin - reach <= p[2] <= box.ZMax + reach):
        return True
    box = small.box
    return any(small.surface.near(p, reach) for p in big.surface.samples(4000)
               if box.XMin <= p[0] <= box.XMax and box.YMin <= p[1] <= box.YMax and box.ZMin <= p[2] <= box.ZMax)

def _fuse(a: Any, b: Any) -> Any | None:
    """A fuse, or None when the kernel lost a part of it or the two did not really join into one body."""
    try:
        out = a.fuse(b)
    except Part.OCCError:
        return None
    if not out.isValid() or not out.Solids or len(out.Solids) >= len(a.Solids) + len(b.Solids):
        return None
    big, small = max(a.Volume, b.Volume), min(a.Volume, b.Volume)
    return None if out.Volume < 0.98 * big + 0.2 * small else out

def _fits_together(a: Any, b: Any, bed: list[float]) -> bool:
    """Whether two boxes taken as one fit the printer in some axis order."""
    box = App.BoundBox(a)
    box.add(b)
    return all(s <= e for s, e in zip(sorted((box.XLength, box.YLength, box.ZLength)), sorted(bed), strict=True))

def _make_pieces(items: list[Item], bed: list[float]) -> list[Piece]:
    """One print beats many: parts of one colour that touch become one piece, unless the bed or the kernel says no."""
    pieces: list[Piece] = []
    left = list(items)
    while left:
        group = [left.pop(0)]
        for it in group:
            for other in list(left):
                if other.color == it.color and _touching(it, other):
                    left.remove(other)
                    group.append(other)
        group.sort(key=lambda it: -it.volume)
        while group:
            current = Piece([group.pop(0)])
            grown = current.shape is not None
            while grown:
                grown = False
                for it in list(group):
                    if it.shape is None or not _fits_together(current.box, it.box, bed):
                        continue
                    if not any(_touching(member, it) for member in current.items):
                        continue
                    joined = _fuse(current.shape, it.shape)
                    if joined is not None:
                        current.shape = joined
                        current.items.append(it)
                        group.remove(it)
                        grown = True
            pieces.append(current)
    return pieces

def _cut_to_bed(pieces: list[Piece], bed: list[float], warn: list[str], lang: str) -> list[Piece]:
    """A part bigger than the bed is cut where the cut shows and weighs least: near its middle, on a small section,
    best where the model has an edge anyway. The two halves plug together like any other parts."""
    out: list[Piece] = []
    queue = [(p, 0) for p in pieces]
    while queue:
        p, times = queue.pop(0)
        size = sorted((p.box.XLength, p.box.YLength, p.box.ZLength))
        if p.shape is None or times >= 4 or all(s <= b for s, b in zip(size, sorted(bed), strict=True)):
            out.append(p)
            continue
        halves = _halves(p)
        if halves is None:
            out.append(p)
            continue
        names = p.labels
        for n, shape in enumerate(halves, 1):
            head = p.items[0]
            half = Piece([Item(head.name, f"{names[0]} {'ab'[n - 1]}", p.color, shape)])
            queue.append((half, times + 1))
        warn.append(_say(lang, f"{names[0]} ist größer als der Bauraum und wurde geteilt; die Hälften werden gesteckt.",
                         f"{names[0]} is larger than the build volume and was cut in two; the halves plug together."))
    return out

def _halves(p: Piece) -> tuple[Any, Any] | None:
    box = p.box
    axis = max("XYZ", key=lambda a: getattr(box, a + "Length"))
    k = "XYZ".index(axis)
    lo, length = getattr(box, axis + "Min"), getattr(box, axis + "Length")
    grid = [lo + length * (0.3 + 0.05 * n) for n in range(9)]
    edges = {round(getattr(f.BoundBox, axis + "Min"), 3) for f in p.shape.Faces
             if isinstance(f.Surface, Part.Plane) and getattr(f.BoundBox, axis + "Length") < 1e-3}
    edges = {e for e in edges if 0.3 <= (e - lo) / length <= 0.7}

    def side(at: float) -> Any:
        size = [box.XLength + 2, box.YLength + 2, box.ZLength + 2]
        size[k] = at - lo + 1
        return Part.makeBox(*size, V(box.XMin - 1, box.YMin - 1, box.ZMin - 1))

    def cost(at: float) -> float:
        try:
            cut = sum(Part.Face(w).Area for w in p.shape.slice(V(*(1.0 if n == k else 0.0 for n in range(3))), at) if w.isClosed())
        except (Part.OCCError, RuntimeError):
            return math.inf
        if cut < 20:
            return math.inf                                    # nothing to put a joint on
        return cut * (1 + abs(at - lo - length / 2) / length) * (0.6 if at in edges else 1.0)

    for at in sorted([*grid, *sorted(edges)[:20]], key=cost)[:6]:
        try:
            one, two = p.shape.common(side(at)), p.shape.cut(side(at))
        except Part.OCCError:
            continue
        if one.isValid() and two.isValid() and one.Solids and two.Solids \
                and abs(one.Volume + two.Volume - p.shape.Volume) < 1e-3 * p.shape.Volume:
            return one, two
    return None

def _triangles(p: Piece) -> list[tuple[Any, float, Any, Any, Any]]:
    """(normal times twice the area, area, corners) of the coarse triangles.

    Of a copy, because a shape that already has fine triangles would hand those out again, and with wide angles:
    tessellate() makes thousands for a small part with fillets."""
    def make() -> list[tuple[Any, float, Any, Any, Any]]:
        mesh = p.mesh if p.shape is None else MeshPart.meshFromShape(
            Shape=p.shape.copy(), LinearDeflection=0.3, AngularDeflection=0.5)
        verts, tris = mesh.Topology
        out = []
        for t in tris:
            a, b, c = (verts[i] for i in t)
            n = (b - a).cross(c - a)
            out.append((n, n.Length / 2, a, b, c))
        return out
    return p._cached("coarse", make)

def _hanging(p: Piece, up: Any) -> tuple[float, list[tuple[int, float, float]]]:
    """The lowest point along `up`, and the triangles that face down: (index, area, height of the lowest corner)."""
    def make() -> tuple[float, list[tuple[int, float, float]]]:
        rows = _triangles(p)
        low = min(q.dot(up) for r in rows for q in r[2:])
        return low, [(i, area, min(q.dot(up) for q in (a, b, c))) for i, (n, area, a, b, c) in enumerate(rows)
                     if area >= 1e-9 and n.dot(up) / (2 * area) < -0.707]
    return p._cached(f"hanging {tuple(up)}", make)

def _held(p: Piece, other: Piece) -> dict[int, int]:
    """Which of the four test points of a triangle lie on the other piece, as bits. Filled as it is asked for: it is
    the same for every direction and every group the two are tried in."""
    return p._cached(f"held by {other.id} {id(other.shape)}", dict)

def _overhang(parts: list[Piece], up: Any) -> float:
    """The share of the surface that hangs in the air when the parts print together with `up` up."""
    low = min(_hanging(p, up)[0] for p in parts)
    total = loose = 0.0
    for p in parts:
        rows = _triangles(p)
        total += p._cached("coarse area", lambda rows=rows: sum(r[1] for r in rows))
        others = [(o, _held(p, o)) for o in parts
                  if o is not p and o.shape is not None and _bbox_near(p.box, o.box, 0.35)]
        for index, area, height in _hanging(p, up)[1]:
            if height - low < 0.3:
                continue
            bits, tests = 0, None
            for o, held in others:
                if index not in held:
                    if tests is None:
                        a, b, c = rows[index][2:]
                        mid = (a + b + c) * (1 / 3)
                        tests = [tuple(q) for q in (mid, (mid + a) * 0.5, (mid + b) * 0.5, (mid + c) * 0.5)]
                    held[index] = sum(1 << k for k, q in enumerate(tests) if o.surface.near(q, 0.35))
                bits |= held[index]
                if bits == 15:
                    break
            loose += area * (1 - bin(bits).count("1") / 4)
    return loose / total if total else 0.0

def _thickness(p: Piece) -> float:
    if p.shape is None:
        return math.inf
    area = p._cached("area", lambda: float(p.shape.Area))
    return 2 * p.volume / area if area > 0 else math.inf

def _shared_box(a: Piece, b: Piece) -> float:
    """How much of the boxes of the two lies on each other, as the area of the two longest sides."""
    sides = sorted(min(getattr(a.box, k + "Max"), getattr(b.box, k + "Max")) - max(getattr(a.box, k + "Min"), getattr(b.box, k + "Min"))
                   for k in "XYZ")
    return max(sides[1], 0.0) * max(sides[2], 0.0)

def _merge_thin(pieces: list[Piece], min_thick: float, alone: set[str],
                near: dict[str, set[str]], bed: list[float]) -> tuple[list[Piece], list[str], dict[str, str]]:
    """A piece too thin for a print of its own goes into its biggest neighbour; the guide says to paint it.

    Only pieces in `alone` are looked at: a thin piece inside a multi-colour print is printed in its colour.
    Returns the pieces left, the labels to paint, and which piece took which."""
    painted: list[str] = []
    into: dict[str, str] = {}
    by_id = {p.id: p for p in pieces}
    for thin in sorted((p for p in pieces if p.id in alone), key=_thickness):
        if thin.rotor or _thickness(thin) >= min_thick:
            continue
        beside = [by_id[i] for i in near.get(thin.id, ()) if i in by_id and i not in into]
        for host in sorted((p for p in beside if not p.rotor and p.shape is not None),
                           key=lambda p: (-round(_shared_box(p, thin), 1), -p.volume)):       # where most of it lies
            joined = _fuse(host.shape, thin.shape) if _fits_together(host.box, thin.box, bed) else None
            if joined is not None:
                host.shape = joined
                host.items += thin.items
                painted += thin.labels
                into[thin.id] = host.id
                pieces.remove(thin)
                break
    return pieces, painted, into

def _centre(pieces: list[Piece]) -> Any:
    centre = V(0, 0, 0)
    total = 0.0
    for p in pieces:
        centre += p.box.Center * p.volume
        total += p.volume
    return centre * (1 / total)
