"""The proportions of the `car` family as plain numbers. No FreeCAD, only the standard library.

x runs from the nose (0) to the tail (1) as a fraction of the length, y is a fraction of half the width,
z a fraction of the height above the ground. The feature lines become a `faired_body` each for the lower
body and the cabin; everything else (glass, lamps, seams) is placed from the same lines, so it fits any size.
"""

from __future__ import annotations

import math
from typing import Any

LOWER_X = (0, .03, .10, .20, .35, .50, .65, .80, .92, .975, 1)
_Y = {  # half widths of the lower body, shared by all styles
    "crown": (.45, .56, .63, .66, .66, .66, .66, .68, .66, .60, .52),
    "shoulder": (.62, .79, .90, .945, .93, .925, .94, .965, .93, .86, .74),
    "widest": (.66, .84, .955, 1, .985, .975, .985, 1, .97, .90, .78),
    "sill": (.58, .75, .88, .93, .93, .925, .93, .94, .90, .82, .70),
}
STYLES: dict[str, dict[str, Any]] = {
    "sports": {
        "width": .43, "height": .285, "wheel": .54, "axles": (.195, .80),
        "centre": (.40, .46, .52, .57, .615, .63, .64, .66, .67, .655, .60),
        "crown": (.40, .47, .56, .62, .62, .62, .64, .69, .68, .66, .60),
        "shoulder": (.36, .42, .52, .59, .57, .565, .59, .64, .62, .60, .55),
        "widest": (.30, .32, .36, .38, .36, .36, .38, .40, .42, .42, .42),
        "sill": (.17, .15, .14, .14, .14, .14, .14, .14, .16, .19, .22),
        "cabin_x": (.29, .36, .44, .52, .60, .70, .80, .90, .96),
        "roof": (.58, .76, .93, 1.0, 1.0, .95, .85, .73, .63),
        "belt": (.52, .56, .57, .57, .58, .60, .61, .60, .54),
        "pillars": (.555,), "lamp_z": (.375, .455), "tail_z": (.50, .575), "grille_z": (.175, .355),
    },
    "sedan": {
        "width": .40, "height": .315, "wheel": .47, "axles": (.18, .79),
        "centre": (.44, .53, .60, .64, .67, .67, .67, .68, .69, .68, .62),
        "crown": (.44, .53, .61, .65, .66, .66, .66, .69, .69, .68, .62),
        "shoulder": (.40, .48, .57, .60, .60, .60, .61, .63, .63, .62, .57),
        "widest": (.32, .35, .38, .40, .39, .39, .40, .41, .42, .42, .42),
        "sill": (.16, .14, .13, .13, .13, .13, .13, .13, .14, .16, .19),
        "cabin_x": (.27, .335, .40, .47, .56, .65, .73, .81, .87),
        "roof": (.63, .79, .935, .995, 1.0, .985, .915, .775, .65),
        "belt": (.57, .60, .61, .61, .61, .615, .62, .62, .58),
        "pillars": (.53,), "lamp_z": (.42, .51), "tail_z": (.50, .59), "grille_z": (.20, .39),
    },
    "suv": {
        "width": .41, "height": .37, "wheel": .43, "axles": (.18, .80),
        "centre": (.46, .55, .60, .625, .645, .645, .645, .65, .65, .64, .60),
        "crown": (.46, .55, .60, .635, .64, .64, .64, .655, .65, .64, .60),
        "shoulder": (.42, .51, .57, .60, .60, .60, .60, .61, .61, .60, .57),
        "widest": (.34, .37, .39, .40, .40, .40, .40, .41, .42, .42, .42),
        "sill": (.18, .16, .15, .15, .15, .15, .15, .15, .16, .18, .20),
        "cabin_x": (.26, .32, .38, .46, .58, .72, .84, .93, .975),
        "roof": (.61, .78, .93, .985, 1.0, .995, .975, .86, .66),
        "belt": (.55, .585, .60, .60, .605, .61, .61, .61, .58),
        "pillars": (.50, .72), "lamp_z": (.45, .53), "tail_z": (.47, .575), "grille_z": (.23, .42),
    },
}
_CABIN_Y = {"roof": .27, "rail": .50, "drip": .66, "belt": .80}      # at the widest station of the cabin


def at(xs: tuple[float, ...], values: tuple[float, ...], x: float) -> float:
    """Straight interpolation in a table."""
    if x <= xs[0]:
        return values[0]
    for x0, x1, a, b in zip(xs, xs[1:], values, values[1:], strict=False):
        if x <= x1:
            return a + (b - a) * (x - x0) / (x1 - x0)
    return values[-1]


def sizes(p: dict[str, Any]) -> dict[str, float]:
    """The measures of the car; 0 in the parameters means "in proportion to the length"."""
    style = STYLES[p["style"]]
    length = p["length"]
    height = p["height"] or style["height"] * length
    width = p["width"] or style["width"] * length
    wheel = p["wheel_d"] or style["wheel"] * height
    return {"length": length, "height": height, "width": width, "wheel_d": wheel,
            "wheel_w": p["wheel_w"] or .17 * width, "gap": max(.8, .009 * length), "skin": max(1.0, .009 * length)}


def _cabin(style: dict[str, Any]) -> dict[str, tuple[tuple[float, float], ...]]:
    """(y, z) of the cabin's lines at every station."""
    out: dict[str, list[tuple[float, float]]] = {k: [] for k in ("top", "roof", "rail", "drip", "belt", "base")}
    n = len(style["cabin_x"])
    for i, (roof, belt) in enumerate(zip(style["roof"], style["belt"], strict=True)):
        taper = 1 - .22 * abs(2 * i / (n - 1) - 1) ** 2.5
        rise = roof - belt
        out["top"].append((0.0, roof))
        out["roof"].append((_CABIN_Y["roof"] * taper, belt + .985 * rise))     # keeps the roof from sagging inwards
        out["rail"].append((_CABIN_Y["rail"] * taper, belt + .93 * rise))
        out["drip"].append((_CABIN_Y["drip"] * taper, belt + .72 * rise))
        out["belt"].append((_CABIN_Y["belt"] * taper, belt))
        out["base"].append((_CABIN_Y["belt"] * taper * .97, belt - .12))
    return {k: tuple(v) for k, v in out.items()}


def lines(p: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """The feature lines of the lower body and the cabin, in mm."""
    style, s = STYLES[p["style"]], sizes(p)
    length, half, height = s["length"], s["width"] / 2, s["height"]
    clear = (s["wheel_d"] + s["gap"] + 1.6) / height           # skin above a wheel arch
    lower: list[dict[str, Any]] = [{"points": [[x * length, 0.0, z * height]
                                               for x, z in zip(LOWER_X, style["centre"], strict=True)]}]
    for name in ("crown", "shoulder", "widest", "sill"):
        pts = []
        for x, y, z in zip(LOWER_X, _Y[name], style[name], strict=True):
            if name in ("crown", "shoulder"):                  # fenders rise over big wheels
                lift = max(0.0, clear + (.03 if name == "crown" else 0) - at(LOWER_X, style[name], style["axles"][0]))
                z += lift * max(math.exp(-((x - a) / .11) ** 2) for a in style["axles"])
            pts.append([x * length, y * half, z * height])
        lower.append({"points": pts, "crease": name in ("shoulder", "sill")})
    lower.append({"points": [[x * length, 0.0, z * height] for x, z in zip(LOWER_X, style["sill"], strict=True)]})
    cabin = [{"points": [[x * length, y * half, z * height] for x, (y, z) in zip(style["cabin_x"], row, strict=True)],
              "crease": name in ("belt", "base")} for name, row in _cabin(style).items()]
    floor = [[q[0], 0.0, q[2]] for q in cabin[-1]["points"]]
    return {"lower": lower, "cabin": [*cabin, {"points": floor}]}


def _span(xs: tuple[float, ...], wanted: list[float]) -> list[float]:
    inner = [x for x in xs if wanted[0] < x < wanted[1]]
    return [wanted[0], *inner, wanted[1]]


def _crossing(xs: tuple[float, ...], values: tuple[float, ...], level: float, rear: bool) -> float:
    """Where the roof line passes a height, from the front or from the rear."""
    steps = [xs[0] + (xs[-1] - xs[0]) * i / 400 for i in range(401)]
    if rear:
        steps.reverse()
    return next((x for x in steps if at(xs, values, x) >= level), steps[-1])


def glass(p: dict[str, Any]) -> dict[str, Any]:
    """Outlines of the windows in mm: `side` as (x, z) of the lower and, backwards, the upper edge (each a smooth
    curve through its points); `front` and `rear` as (x, half width in y)."""
    style, s = STYLES[p["style"]], sizes(p)
    length, half, height = s["length"], s["width"] / 2, s["height"]
    xs, roof, cabin = style["cabin_x"], style["roof"], _cabin(style)
    drip = tuple(z for _y, z in cabin["drip"])
    belt = style["belt"]
    frame = max(.035, 1.1 / height)
    open_at = [x for x in (xs[0] + (xs[-1] - xs[0]) * i / 200 for i in range(201))
               if at(xs, drip, x) - at(xs, belt, x) > 2.6 * frame]
    x0, x1 = open_at[0], open_at[-1]
    post = max(.016, 1.6 / length)
    edges = [x0, *(v for q in style["pillars"] for v in (q - post / 2, q + post / 2)), x1]
    side = []
    for a, b in zip(edges[::2], edges[1::2], strict=True):
        stations = _span(xs, [a, b])
        low = [(x * length, (at(xs, belt, x) + frame) * height) for x in stations]
        high = [(x * length, (at(xs, drip, x) - .3 * frame) * height) for x in reversed(stations)]
        side.append({"low": low, "high": high})
    out: dict[str, Any] = {"side": side}
    for name, rear in (("front", False), ("rear", True)):
        body = at(LOWER_X, style["centre"], xs[-1] if rear else xs[0])
        a, b = (_crossing(xs, roof, level, rear) for level in (body + .07, .955))
        stations = _span(xs, sorted((a, b)))
        out[name] = [(x * length, half * (at(xs, tuple(y for y, _z in cabin["rail"]), x) * .65
                                          + at(xs, tuple(y for y, _z in cabin["drip"]), x) * .35))
                     for x in stations]
    return out
