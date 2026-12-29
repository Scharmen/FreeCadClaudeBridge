"""How wide lines and letters really are in the print, against the line a printer lays there.

A slicer does not print with the nozzle's width: the usual profiles for a 0.4 mm nozzle lay 0.5 mm wide lines on
the bed and 0.42 mm above. A stroke of 0.4 mm is as wide as the nozzle and still falls out of the first layer, and
one of 0.8 mm holds one line but not two, so the lettering on the visible side comes out frayed and with gaps.
Standard library only; the server has an identical copy.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from typing import Any

Point = Sequence[float]
Segment = tuple[tuple[float, float], tuple[float, float]]

LAYER_MM = 0.2
MIN_RUN_MM = 1.5       # outline that is too narrow in one go: less is a corner or the tip of a letter
MIN_TOTAL_MM = 3.0     # and all of it together, both sides of a stroke counted
MAX_LEVELS = 12
CELL_MM = 1.0


def line_widths(nozzle: float) -> tuple[float, float]:
    """The line on the bed and the line above it, as the usual slicer profiles set them."""
    return round(min(1.25 * nozzle, nozzle + 0.1), 2), round(nozzle + 0.02, 2)


def safe_width(nozzle: float, first: bool = True) -> float:
    """What a stroke should have at least: room for two lines side by side, on a round number."""
    return math.ceil(20 * line_widths(nozzle)[0 if first else 1] - 1e-6) / 10


def levels(low: float, high: float, flats: Iterable[float], floor: float) -> list[tuple[float, bool]]:
    """Heights worth a look: (z, is it the first layer). One between every two flat faces, so that lettering
    0.6 mm high is seen on a tall model too; `floor` is the bed."""
    out: list[tuple[float, bool]] = []
    start = low
    if low <= floor + LAYER_MM / 2:
        out.append((floor + LAYER_MM / 2 + 0.0013, True))
        start = floor + LAYER_MM
    steps = sorted({round(z, 2) for z in flats if start < z < high} | {start, high})
    middles = [(a + b) / 2 + 0.0013 for a, b in zip(steps, steps[1:], strict=False) if b - a >= LAYER_MM / 2]
    if len(middles) > MAX_LEVELS:
        middles = [middles[round(i * (len(middles) - 1) / (MAX_LEVELS - 1))] for i in range(MAX_LEVELS)]
    return out + [(z, False) for z in middles]


def cut(triangles: Iterable[Sequence[Point]], z: float) -> list[Segment]:
    """The outline at a height, the solid to the left of every segment (faces point outwards)."""
    out: list[Segment] = []
    for t in triangles:
        above = [p[2] > z for p in t]
        if above[0] == above[1] == above[2]:
            continue
        ends: dict[bool, tuple[float, float]] = {}
        for i in range(3):
            j = (i + 1) % 3
            if above[i] != above[j]:
                a, b = (t[j], t[i]) if above[i] else (t[i], t[j])      # upwards: neighbours cut at the very same point
                f = (z - a[2]) / (b[2] - a[2])
                ends[above[i]] = (a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]))
        if math.dist(ends[True], ends[False]) > 1e-6:
            out.append((ends[True], ends[False]))
    return out


def widths(outline: list[Segment], reach: float) -> list[list[tuple[float, float]]]:
    """Straight across the solid from everywhere on the outline, for each segment: (width, length of outline that
    has it). `reach` stands for wider, or for another side that does not run about parallel."""
    grid: dict[tuple[int, int], list[int]] = {}
    ways: list[tuple[float, float, float]] = []
    for i, (a, b) in enumerate(outline):
        length = math.dist(a, b)
        ways.append(((b[0] - a[0]) / length, (b[1] - a[1]) / length, length))
        for x in range(math.floor(min(a[0], b[0]) / CELL_MM), math.floor(max(a[0], b[0]) / CELL_MM) + 1):
            for y in range(math.floor(min(a[1], b[1]) / CELL_MM), math.floor(max(a[1], b[1]) / CELL_MM) + 1):
                grid.setdefault((x, y), []).append(i)
    out: list[list[tuple[float, float]]] = []
    for i, (a, b) in enumerate(outline):
        row: list[tuple[float, float]] = []
        ux, uy, length = ways[i]
        nx, ny = -uy, ux
        count = max(1, math.ceil(length / 0.5))
        for k in range(count):
            f = (k + 0.5) / count
            ox, oy = a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])
            best = reach
            tx, ty = ox + nx * reach, oy + ny * reach
            near: set[int] = set()
            for x in range(math.floor(min(ox, tx) / CELL_MM), math.floor(max(ox, tx) / CELL_MM) + 1):
                for y in range(math.floor(min(oy, ty) / CELL_MM), math.floor(max(oy, ty) / CELL_MM) + 1):
                    near.update(grid.get((x, y), ()))
            for j in near:
                vx, vy, other = ways[j]
                if j == i or ux * vx + uy * vy > -0.9:
                    continue
                (px, py), _ = outline[j]
                cross = nx * vy - ny * vx
                far = ((px - ox) * vy - (py - oy) * vx) / cross
                along = ((px - ox) * ny - (py - oy) * nx) / cross
                if 1e-3 < far < best and -1e-6 <= along <= other + 1e-6:
                    best = far
            row.append((best, length / count))
        out.append(row)
    return out


def rings(outline: list[Segment]) -> list[list[int]]:
    """The segments in the order of the outline, one list for each closed line."""
    starts: dict[tuple[float, float], list[int]] = {}
    for i, (a, _b) in enumerate(outline):
        starts.setdefault(a, []).append(i)
    used = [False] * len(outline)
    out: list[list[int]] = []
    for i in range(len(outline)):
        ring: list[int] = []
        at: int | None = i
        while at is not None and not used[at]:
            used[at] = True
            ring.append(at)
            at = next((j for j in starts.get(outline[at][1], ()) if not used[j]), None)
        if ring:
            out.append(ring)
    return out


def _runs(samples: list[tuple[float, float]], reach: float) -> list[list[tuple[float, float]]]:
    """The stretches of a closed line that are narrower than `reach` without a break."""
    wide = next((i for i, (width, _l) in enumerate(samples) if width >= reach), 0)
    out: list[list[tuple[float, float]]] = [[]]
    for width, length in samples[wide:] + samples[:wide]:
        if width < reach:
            out[-1].append((width, length))
        elif out[-1]:
            out.append([])
    return out


def too_narrow(outline: list[Segment], line: float) -> float | None:
    """The usual width of the strokes that are narrower than a line, or None if there are none."""
    reach = line - 0.005
    across = widths(outline, reach)
    rows: list[tuple[float, float]] = []
    for ring in rings(outline):
        for stretch in _runs([s for i in ring for s in across[i]], reach):
            if sum(length for _w, length in stretch) >= MIN_RUN_MM:
                rows += stretch
    rows.sort()
    total = sum(length for _w, length in rows)
    if total < MIN_TOTAL_MM:
        return None
    run = 0.0
    for width, length in rows:
        run += length
        if run >= total / 2:
            return round(width, 2)
    return None


def worst(outlines: Iterable[tuple[list[Segment], float, bool]], nozzle: float, floor: float) -> dict[str, Any] | None:
    """The strokes that suit the lines least, out of (outline, height, first layer or not). `lost`: narrower than
    one line. On the first layer, the side one sees, also those too narrow for two lines; `on_bed`: there are such."""
    first_line, line = line_widths(nozzle)
    found: list[dict[str, Any]] = []
    for outline, z, first in outlines:
        need = first_line if first else line
        width, lost = too_narrow(outline, need), True
        if width is None and first:
            width, lost = too_narrow(outline, 2 * need), False
        if width is not None:
            found.append({"mm": width, "line": need, "z": round(z - floor, 2), "first": first, "lost": lost,
                          "safe": safe_width(nozzle, first)})
    if not found:
        return None
    return {**min(found, key=badness), "on_bed": any(f["first"] for f in found)}


def badness(found: dict[str, Any]) -> tuple[bool, float]:
    """Sorts findings, the worst first."""
    return not found["lost"], found["mm"] / found["line"]


def narrowest(verts: Sequence[Point], tris: Iterable[Sequence[int]], nozzle: float,
              floor: float = 0.0) -> dict[str, Any] | None:
    """The strokes of one body that suit the printed line least (see `worst`)."""
    corners = [(verts[a], verts[b], verts[c]) for a, b, c in tris]
    if not corners:
        return None
    flats = {t[0][2] for t in corners if t[0][2] == t[1][2] == t[2][2]}
    heights = [p[2] for t in corners for p in t]
    return worst(((cut(corners, z), z, first) for z, first in levels(min(heights), max(heights), flats, floor)),
                 nozzle, floor)
