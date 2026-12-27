"""Point queries on a triangle mesh in pure Python, for parts with thousands of faces.

The kernel's isInside and distToShape cost seconds per call on such a part, and the export asks thousands of times.
Grids find the few triangles that matter: columns over XY for rays, small cubes for distances.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence

Vec = Sequence[float]
GRID = 64
FINEST = 256
CUBE_MM = 0.5                      # smaller cubes cost more to walk through than they save
DEEP = 0.03                        # mm a corner has to lie inside another body to count as an overlap
JITTER = (1.3711e-5, 2.1173e-5)    # keeps a ray from running exactly along an edge


def _closest_on_triangle(p: Vec, a: Vec, b: Vec, c: Vec) -> tuple[float, float, float]:
    ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    ap = (p[0] - a[0], p[1] - a[1], p[2] - a[2])
    d1 = ab[0] * ap[0] + ab[1] * ap[1] + ab[2] * ap[2]
    d2 = ac[0] * ap[0] + ac[1] * ap[1] + ac[2] * ap[2]
    if d1 <= 0 and d2 <= 0:
        return (a[0], a[1], a[2])
    bp = (p[0] - b[0], p[1] - b[1], p[2] - b[2])
    d3 = ab[0] * bp[0] + ab[1] * bp[1] + ab[2] * bp[2]
    d4 = ac[0] * bp[0] + ac[1] * bp[1] + ac[2] * bp[2]
    if d3 >= 0 and d4 <= d3:
        return (b[0], b[1], b[2])
    vc = d1 * d4 - d3 * d2
    if vc <= 0 and d1 >= 0 and d3 <= 0:
        t = d1 / (d1 - d3)
        return (a[0] + t * ab[0], a[1] + t * ab[1], a[2] + t * ab[2])
    cp = (p[0] - c[0], p[1] - c[1], p[2] - c[2])
    d5 = ab[0] * cp[0] + ab[1] * cp[1] + ab[2] * cp[2]
    d6 = ac[0] * cp[0] + ac[1] * cp[1] + ac[2] * cp[2]
    if d6 >= 0 and d5 <= d6:
        return (c[0], c[1], c[2])
    vb = d5 * d2 - d1 * d6
    if vb <= 0 and d2 >= 0 and d6 <= 0:
        t = d2 / (d2 - d6)
        return (a[0] + t * ac[0], a[1] + t * ac[1], a[2] + t * ac[2])
    va = d3 * d6 - d5 * d4
    if va <= 0 and d4 - d3 >= 0 and d5 - d6 >= 0:
        t = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        return (b[0] + t * (c[0] - b[0]), b[1] + t * (c[1] - b[1]), b[2] + t * (c[2] - b[2]))
    den = 1.0 / (va + vb + vc)
    v, w = vb * den, vc * den
    return (a[0] + ab[0] * v + ac[0] * w, a[1] + ab[1] * v + ac[1] * w, a[2] + ab[2] * v + ac[2] * w)


class Surface:
    def __init__(self, verts: Sequence[Vec], tris: Sequence[Sequence[int]]) -> None:
        self.verts = [(float(v[0]), float(v[1]), float(v[2])) for v in verts]
        self.tris = [(int(t[0]), int(t[1]), int(t[2])) for t in tris]
        xs, ys, zs = ([v[k] for v in self.verts] for k in range(3))
        self.box = ((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))
        self.x0, self.y0 = self.box[0][0], self.box[0][1]
        span = max(max(xs) - self.x0, max(ys) - self.y0, 1e-9)
        self.cell = span / min(FINEST, max(GRID, int(math.sqrt(len(self.tris) / 2))))
        self.cube = max(span / GRID, (max(zs) - min(zs)) / GRID, CUBE_MM)
        self._columns: dict[tuple[int, int], list[tuple[float, Vec, Vec, Vec, float]]] = {}
        self._cubes: dict[tuple[int, int, int], list[int]] = {}

    def _ix(self, x: float) -> int:
        return math.floor((x - self.x0) / self.cell)

    def _iy(self, y: float) -> int:
        return math.floor((y - self.y0) / self.cell)

    def _column(self, x: float, y: float) -> list[tuple[float, Vec, Vec, Vec, float]]:
        """The triangles a vertical line can cross there, each with its highest z. Upright ones are never crossed."""
        if not self._columns:
            for t in self.tris:
                a, b, c = (self.verts[n] for n in t)
                den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
                if abs(den) < 1e-18:
                    continue
                row = (max(a[2], b[2], c[2]), a, b, c, den)
                for i in range(self._ix(min(a[0], b[0], c[0])), self._ix(max(a[0], b[0], c[0])) + 1):
                    for j in range(self._iy(min(a[1], b[1], c[1])), self._iy(max(a[1], b[1], c[1])) + 1):
                        self._columns.setdefault((i, j), []).append(row)
            self._columns.setdefault((-1, -1), [])                 # made, even when every triangle stands upright
        return self._columns.get((self._ix(x), self._iy(y)), [])

    def near(self, p: Vec, tol: float) -> bool:
        """Is the point within `tol` of the surface?"""
        lo, hi = self.box
        if not (lo[0] - tol <= p[0] <= hi[0] + tol and lo[1] - tol <= p[1] <= hi[1] + tol
                and lo[2] - tol <= p[2] <= hi[2] + tol):
            return False
        seen: set[int] = set()
        for cube in self._around([p[k] - tol for k in range(3)], [p[k] + tol for k in range(3)]):
            for index in cube:
                if index in seen:
                    continue
                seen.add(index)
                a, b, c = self.tris[index]
                q = _closest_on_triangle(p, self.verts[a], self.verts[b], self.verts[c])
                if (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 + (q[2] - p[2]) ** 2 <= tol * tol:
                    return True
        return False

    def _reach(self, index: int) -> tuple[list[float], list[float]]:
        """The box around one triangle."""
        a, b, c = (self.verts[n] for n in self.tris[index])
        return [min(a[k], b[k], c[k]) for k in range(3)], [max(a[k], b[k], c[k]) for k in range(3)]

    def _around(self, lo: Vec, hi: Vec) -> Iterator[list[int]]:
        """The triangles in the cubes between two corners. The cubes are made when first asked for."""
        cell = self.cube
        if not self._cubes:
            for index in range(len(self.tris)):
                a, b = self._reach(index)
                for i in range(math.floor(a[0] / cell), math.floor(b[0] / cell) + 1):
                    for j in range(math.floor(a[1] / cell), math.floor(b[1] / cell) + 1):
                        for k in range(math.floor(a[2] / cell), math.floor(b[2] / cell) + 1):
                            self._cubes.setdefault((i, j, k), []).append(index)
        # nothing lies outside the box of the part, so the search does not go there
        first = [math.floor(max(lo[n], self.box[0][n]) / cell) for n in range(3)]
        last = [math.floor(min(hi[n], self.box[1][n]) / cell) for n in range(3)]
        for i in range(first[0], last[0] + 1):
            for j in range(first[1], last[1] + 1):
                for k in range(first[2], last[2] + 1):
                    cube = self._cubes.get((i, j, k))
                    if cube:
                        yield cube

    def apart(self, other: Surface, gap: float) -> bool:
        """True only when the two surfaces surely keep more than `gap` between them (compares the boxes of the
        triangles, so it may say False for surfaces that are close but do not touch)."""
        few, many = (self, other) if len(self.tris) <= len(other.tris) else (other, self)
        lo, hi = many.box
        for index in range(len(few.tris)):
            a, b = few._reach(index)
            a, b = [v - gap for v in a], [v + gap for v in b]
            if any(a[k] > hi[k] or b[k] < lo[k] for k in range(3)):
                continue
            a, b = [max(a[k], lo[k]) for k in range(3)], [min(b[k], hi[k]) for k in range(3)]
            for cube in many._around(a, b):
                for n in cube:
                    c, d = many._reach(n)
                    if all(a[k] <= d[k] and c[k] <= b[k] for k in range(3)):
                        return False
        return True

    def overlap(self, other: Surface, gap: float) -> bool | None:
        """Do the two bodies share space? None: too close to tell from the triangles (they touch, or cross without
        a corner inside); `gap` is how far the triangles may be off the real surface."""
        if self.apart(other, gap):
            return self._holds(other) or other._holds(self)
        for a, b in ((self, other), (other, self)):
            lo, hi = b.box
            inner = [p for p in a.verts if all(lo[k] < p[k] < hi[k] for k in range(3))]
            for p in inner[::max(1, len(inner) // 200)]:
                if b.inside(p) and not b.near(p, gap + DEEP):
                    return True
        return None

    def _holds(self, other: Surface) -> bool:
        """The other one, which does not touch this surface, lies inside: three rays vote."""
        verts = other.verts
        return sum(self.inside(verts[n * (len(verts) - 1) // 2]) for n in range(3)) >= 2

    def inside(self, p: Vec) -> bool:
        """Is the point inside the closed mesh? Counts the crossings of a ray going up."""
        lo, hi = self.box
        x, y, z = p[0] + JITTER[0], p[1] + JITTER[1], p[2]
        if not (lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1] and lo[2] <= z <= hi[2]):
            return False
        crossings = 0
        for top, a, b, c, den in self._column(x, y):
            if top <= z:
                continue
            u = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / den
            v = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / den
            w = 1 - u - v
            if u >= 0 and v >= 0 and w >= 0 and u * a[2] + v * b[2] + w * c[2] > z:
                crossings += 1
        return crossings % 2 == 1

    def samples(self, count: int) -> list[tuple[float, float, float]]:
        """Points on the surface, spread over the vertices."""
        step = max(1, len(self.verts) // count)
        return self.verts[::step][:count]
