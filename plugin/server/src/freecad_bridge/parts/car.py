"""The `car` family: a complete toy or model car as separate, coloured solids. Runs inside freecadcmd.

Glass, lamps, grille and diffuser are cut out of the body itself (a layer of its own skin inside an outline),
so they sit flush on the curved surface at any size and leave exactly the pocket they came from.
"""

from __future__ import annotations

import math
from typing import Any

import car_shape
import FreeCAD as App
import Part

V = App.Vector
DARK, GLASS, SILVER = "#1a1a1c", "#2b3640", "#b9bcc0"


def _prism(points: list[Any], along: Any) -> Any:
    return Part.Face(Part.makePolygon([*points, points[0]])).extrude(along)


def _smooth_prism(low: list[Any], high: list[Any], along: Any) -> Any:
    """Between two curves that run in opposite directions, joined by straight edges."""
    edges = []
    for run, after in ((low, high), (high, low)):
        curve = Part.BSplineCurve()
        curve.interpolate(run)
        edges += [curve.toShape(), Part.makeLine(run[-1], after[0])]
    return Part.Face(Part.Wire(edges)).extrude(along)


def _layer(body: Any, prism: Any, inwards: Any) -> Any:
    """The body's skin inside an outline: the part of it that a copy moved inwards no longer covers."""
    region = body.common(prism)
    moved = body.copy()
    moved.translate(inwards)
    return region.cut(moved)


def _solid(shape: Any) -> Any:
    """The biggest solid; slivers from the outline's edge are dropped."""
    if not shape.Solids:
        raise ValueError("a detail does not touch the body at this size; change height or width towards the default")
    return max(shape.Solids, key=lambda s: s.Volume)


def _mirrored(shape: Any) -> Any:
    return shape.mirror(V(0, 0, 0), V(0, 1, 0))


def _ring(points: list[Any], width: float, along: Any) -> Any:
    face = Part.Face(Part.makePolygon([*points, points[0]]))
    return face.cut(face.makeOffset2D(-width, 2)).extrude(along)


def _honeycomb(y0: float, y1: float, z0: float, z1: float, depth: float, cell: float, bar: float) -> Any:
    """Hexagonal holes running along x, clipped by the frame."""
    radius = (cell - bar) / math.sqrt(3)
    tools = []
    for j in range(-1, int((z1 - z0) / (cell * .866)) + 2):
        for i in range(-1, int((y1 - y0) / cell) + 2):
            cy, cz = y0 + (i + .5 * (j % 2)) * cell, z0 + (j + .35) * cell * .866
            pts = [V(-1, cy + radius * math.cos(math.radians(60 * k + 30)),
                     cz + radius * math.sin(math.radians(60 * k + 30))) for k in range(6)]
            tools.append(_prism(pts, V(depth + 1, 0, 0)))
    return Part.makeCompound(tools).common(Part.makeBox(depth + 1, y1 - y0, z1 - z0, V(-1, y0, z0)))


def car(p: dict[str, Any], kit: Any) -> dict[str, Any]:
    """Parts by name. `kit` is the builders module (faired_body, wheel)."""
    style, s = car_shape.STYLES[p["style"]], car_shape.sizes(p)
    length, width, height, gap, skin = (s[k] for k in ("length", "width", "height", "gap", "skin"))
    half, wheel_r, wheel_w = width / 2, s["wheel_d"] / 2, s["wheel_w"]
    shape_lines = car_shape.lines(p)
    lower = kit.faired_body({"lines": shape_lines["lower"], "poles": 11, "name": "L"})["L"]
    cabin = kit.faired_body({"lines": shape_lines["cabin"], "poles": 9, "name": "C"})["C"]
    out: dict[str, Any] = {}
    cuts: list[Any] = []

    # ----- glass, from the cabin's own skin
    windows = car_shape.glass(p)
    for n, outline in enumerate(windows["side"], 1):
        low, high = ([V(x, 0, z) for x, z in outline[edge]] for edge in ("low", "high"))
        pane = _solid(_layer(cabin, _smooth_prism(low, high, V(0, width, 0)), V(0, -skin, 0)))
        out[f"WindowL{n}"], out[f"WindowR{n}"] = _mirrored(pane), pane
    for name, key, dx in (("Windscreen", "front", skin), ("RearWindow", "rear", -skin)):
        plan = _smooth_prism([V(x, y, 0) for x, y in windows[key]],
                             [V(x, -y, 0) for x, y in reversed(windows[key])], V(0, 0, 2 * height))
        out[name] = _solid(_layer(cabin, plan, V(dx, 0, -skin)))
    cuts += list(out.values())

    # ----- lamps, grille and diffuser, from the lower body's skin
    for name, (z0, z1), front in (("Headlamp", style["lamp_z"], True), ("Taillamp", style["tail_z"], False)):
        x0, inwards = (-1.0, V(1.6 * skin, 0, 0)) if front else (.86 * length, V(-1.6 * skin, 0, 0))
        reach = V(.16 * length, 0, 0)
        slant = .035 * height * (1 if front else -.4)
        ya, yb = (.40, .80) if front else (.30, .80)
        outline = [V(x0, ya * half, z0 * height), V(x0, yb * half, z0 * height + slant),
                   V(x0, yb * half, z1 * height + slant), V(x0, ya * half, z1 * height)]
        whole = _solid(_layer(lower, _prism(outline, reach), inwards))
        frame = whole.common(_ring(outline, max(.5, .1 * (z1 - z0) * height), reach))
        lens = _solid(whole.cut(frame))
        bezel = _solid(whole.cut(lens))
        for side, turn in (("R", False), ("L", True)):
            out[name + side] = _mirrored(lens) if turn else lens
            out[f"{name}Frame{side}"] = _mirrored(bezel) if turn else bezel
            cuts.append(_mirrored(whole) if turn else whole)
    gy, (g0, g1) = .50 * half, (v * height for v in style["grille_z"])
    trapeze = [V(-1, -gy, g0), V(-1, gy, g0), V(-1, .86 * gy, g1), V(-1, -.86 * gy, g1)]
    grille = _solid(_layer(lower, _prism(trapeze, V(.12 * length, 0, 0)), V(2.4 * skin, 0, 0)))
    cell, rim = max(2.6, .024 * length), max(.8, .007 * length)
    holes = _honeycomb(-.86 * gy + rim, .86 * gy - rim, g0 + rim, g1 - rim, 1.4 * skin, cell, max(.7, .23 * cell))
    cuts.append(grille)
    out["Grille"] = _solid(grille.cut(holes))

    z_tail = style["sill"][-1] * height
    ramp = [V(.86 * length, -.46 * half, 0), V(length + 1, -.46 * half, 0),
            V(length + 1, -.46 * half, z_tail + .13 * height), V(.86 * length, -.46 * half, style["sill"][7] * height)]
    plug = _solid(lower.common(_prism(ramp, V(0, .92 * half, 0))))
    cuts.append(plug)
    fins, fin = 6, max(.9, .008 * length)
    pitch = (.92 * half - fin) / (fins - 1)
    channel = [V(.84 * length, 0, -1), V(length + 2, 0, -1), V(length + 2, 0, z_tail + .13 * height - skin),
               V(.84 * length, 0, style["sill"][7] * height - skin)]
    slots = []
    for i in range(fins - 1):
        slot = _prism(channel, V(0, pitch - fin, 0))
        slot.translate(V(0, -.46 * half + fin + i * pitch, 0))
        slots.append(slot)
    out["Diffuser"] = _solid(plug.cut(slots))

    # ----- the body: arches, axle holes, seams
    body = lower.fuse(cabin)
    axle_xs = [a * length for a in style["axles"]]
    hub_y = half - wheel_w / 2 - .015 * width
    bore = max(2.0, .025 * length)
    for x in axle_xs:
        depth = wheel_w + .015 * width + gap
        arch = Part.makeCylinder(wheel_r + gap, depth + half, V(x, half - depth, wheel_r), V(0, 1, 0))
        cuts += [arch, _mirrored(arch),
                 Part.makeCylinder(bore / 2 + .25, width, V(x, -half, wheel_r), V(0, 1, 0))]
    groove = max(.5, .004 * length)
    door0, door1 = axle_xs[0] + wheel_r + gap + .045 * length, style["pillars"][0] * length + groove
    sill = (style["sill"][5] + .06) * height
    belt = (car_shape.at(style["cabin_x"], style["belt"], .5) - .02) * height
    door = [V(door0, .6 * half, sill), V(door1, .6 * half, sill), V(door1 + .02 * length, .6 * half, belt),
            V(door0, .6 * half, belt)]
    seam = _layer(lower, _ring(door, groove, V(0, half, 0)), V(0, -groove, 0))
    hood0, hood1 = .07 * length, (style["cabin_x"][0] - .012) * length
    hood = [V(hood0, -.40 * half, 0), V(hood1, -.60 * half, 0), V(hood1, .60 * half, 0), V(hood0, .40 * half, 0)]
    cuts += [seam, _mirrored(seam), _layer(lower, _ring(hood, groove, V(0, 0, height)).common(
        Part.makeBox(length, width, height, V(0, -half, .4 * height))), V(0, 0, -groove))]
    mirror_x = (style["cabin_x"][0] + .085) * length
    mirror = Part.makeSphere(1.0)
    scale = App.Matrix()
    scale.scale(.017 * length, .10 * half, .05 * height)
    mirror = mirror.transformGeometry(scale)
    mirror.translate(V(mirror_x, .92 * half, belt + .075 * height))
    arm = Part.makeCylinder(max(.8, .008 * length), .34 * half, V(mirror_x, .60 * half, belt + .045 * height),
                            V(0, 1, .08))
    mirror = mirror.fuse(arm)
    body = body.fuse([mirror, _mirrored(mirror)])
    for cut in cuts:                              # one by one: a failing cut names itself in the traceback
        body = body.cut(cut)
    out = {"Body": _solid(body), **out}

    # ----- exhaust, axles, wheels
    pipe_r = max(1.2, .016 * length)
    pipe_z = z_tail + .10 * height
    pipe = Part.makeCylinder(pipe_r, .05 * length, V(.955 * length, .58 * half, pipe_z), V(1, 0, 0))
    out["Body"] = _solid(out["Body"].cut([pipe, _mirrored(pipe)]))
    pipe = pipe.cut(Part.makeCylinder(.65 * pipe_r, .03 * length, V(.98 * length, .58 * half, pipe_z), V(1, 0, 0)))
    out["ExhaustR"], out["ExhaustL"] = pipe, _mirrored(pipe)
    one = kit.wheel({"diameter": s["wheel_d"], "width": wheel_w, "rim": .68 * s["wheel_d"], "rim_width": 0.0,
                     "spokes": p["spokes"], "spoke_width": 0.0, "hub": 0.0, "bore": bore,
                     "grooves": max(2, int(wheel_w / 2.6)), "groove_depth": max(.4, .025 * s["wheel_d"]),
                     "disc": 0.0, "brake_side": "-y"})
    for end, x in zip("FR", axle_xs, strict=True):
        for side, y in (("R", hub_y), ("L", -hub_y)):
            for part, solid in one.items():
                placed = solid.copy()
                placed.translate(V(x, y, wheel_r))
                out[f"{part}{end}{side}"] = placed
        reach = hub_y + .45 * wheel_w
        out[f"Axle{end}"] = Part.makeCylinder(bore / 2 - .05, 2 * reach, V(x, -reach, wheel_r), V(0, 1, 0))
    return out


def colour(name: str, p: dict[str, Any]) -> str:
    """The colour a part should print in."""
    if name == "Body":
        return p["color"]
    if name.startswith(("Window", "Windscreen", "RearWindow")):
        return GLASS
    if name in ("HeadlampR", "HeadlampL"):
        return "#f2f4f2"
    if name in ("TaillampR", "TaillampL"):
        return "#d01818" if p["color"].lower() not in ("#d01818", "#c8102e") else "#ff5a36"
    return SILVER if name.startswith(("Rim", "Axle", "Exhaust")) else DARK
