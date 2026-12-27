# ruff: noqa: E501
"""Joints between prints. Everything plugs: loose dowels between two big parts, the seat a piece's own shape gives it,
a keyed peg that is part of the smaller piece, a tongue in a groove on a narrow contact, a pocket the piece sinks into,
a post where only curved faces meet. When the kernel cannot cut one, the next is tried; glue is what is left for meshes."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import FreeCAD as App
import Part

from .common import CUT_KEEPS, DUST, MAX_FACES, TOUCH, Piece, V, _bbox_near, _say

PEG_SIZES = (1.5, 1.0, 0.8)   # times the dowel diameter, biggest first
BIG_PART = 12.0               # mm: two parts at least this thick take loose dowels and both stay flat on the bed
NEARLY = 1.0                  # mm: a part this close to its host was meant to sit on it
SHOULDER = 0.4                # mm of flat face around a peg
CLEAR = 40.0                  # mm a part has to come out straight before it counts as free
HAIR = 0.3                    # mm of air under a part that still counts as standing on its host
SNAP = 0.6                    # mm a hook may stand over
SKIN = 0.15                   # mm under the surface where a sliding part is tested
RIB = 0.6                     # mm: diameter of a crush rib on a peg
CRUSH = 0.05                  # mm a rib is wider than its hole
SEAT_SHARE = 0.25             # of a part's surface in contact, in two directions: its shape holds it
SEAT_DEPTH = 0.6              # mm it has to sit in the host
BATCH = 16                    # sockets cut into a host at once
SEAT_FACES = 60               # a seat gets its gap only on parts simple enough to grow safely


def _face_points(face: Any) -> list[tuple[Any, Any]]:
    """A grid of points on a face, each with its outward normal."""
    u0, u1, v0, v1 = face.ParameterRange
    out = []
    for a in (0.15, 0.32, 0.5, 0.68, 0.85):
        for b in (0.15, 0.32, 0.5, 0.68, 0.85):
            u, w = u0 + (u1 - u0) * a, v0 + (v1 - v0) * b
            if face.isPartOfDomain(u, w):
                out.append((face.valueAt(u, w), face.normalAt(u, w)))
    return out

def _has_room(piece: Piece, point: Any, normal: Any, r: float, depth: float) -> bool:
    """Is there material along `normal`, deep enough and wide enough around the hole?"""
    side = normal.cross(V(1, 0, 0))
    if side.Length < 0.1:
        side = normal.cross(V(0, 1, 0))
    side.normalize()
    other = normal.cross(side)
    tests = [point + normal * (depth + 0.3)]
    for at in (0.3, depth):
        for s, t in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            tests.append(point + normal * at + side * (r * s) + other * (r * t))
    surface = piece.surface
    return all(surface.inside((q.x, q.y, q.z)) for q in tests)

def _regions(small: Piece, big: Piece) -> list[tuple[Any, Any]]:
    """Where flat faces of the two really lie on each other: (the shared face, normal into `big`), biggest first.

    Sampling a whole face misses a narrow contact, such as a roof on the top of thin walls."""
    out = []
    mine = sorted((f for f in small.shape.Faces if isinstance(f.Surface, Part.Plane)), key=lambda f: -f.Area)[:MAX_FACES]
    theirs = [g for g in big.shape.Faces if isinstance(g.Surface, Part.Plane) and _bbox_near(g.BoundBox, small.box, TOUCH)]
    for f in mine:
        if not _bbox_near(f.BoundBox, big.box, TOUCH):
            continue
        normal = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        for g in theirs:
            if not _bbox_near(f.BoundBox, g.BoundBox, TOUCH):
                continue
            if normal.dot(g.normalAt(*g.Surface.parameter(g.CenterOfMass))) > -0.9999:
                continue
            away = (g.CenterOfMass - f.CenterOfMass).dot(normal)
            if abs(away) > TOUCH:
                continue
            try:
                shared = f.common(g.translated(normal * -away) if abs(away) > 1e-7 else g)
            except (Part.OCCError, RuntimeError):
                continue
            out += [(c, normal) for c in shared.Faces if c.Area > 1.0]
    return sorted(out, key=lambda c: -c[0].Area)

def _spots(region: Any, normal: Any, r: float) -> list[Any]:
    """Points of a shared face with room for a circle of radius r around them."""
    points = [region.CenterOfMass] + [q for q, _ in _face_points(region)]
    try:
        inner = region.makeOffset2D(-r)
        points += [v.Point for v in inner.Vertexes[:24]] + [e.CenterOfMass for e in inner.Edges[:24]]
    except (Part.OCCError, RuntimeError, ValueError):
        pass                                                       # nothing left that far from the edge
    return [q for q in points if _on_face(region, q, normal, 0.98 * r)]

def _slides(small: Piece, big: Piece, way: Any) -> bool:
    """Can the piece leave its host in a straight line along `way`? Then it goes in the same way back.

    A few spots may stand in the way by up to SNAP: that is a snap hook or a lip, and plastic gives that much."""
    def make() -> list[Any]:
        out = []
        for face in sorted(small.shape.Faces, key=lambda f: -f.Area)[:MAX_FACES]:
            out += [q - n * SKIN for q, n in _face_points(face)]                # just under the skin, so that sliding along is free
        step = max(1, len(out) // 160)
        return [q for q in out[::step] if small.surface.inside(tuple(q))]
    points = small._cached("under_skin", make)
    if not points:
        return True
    reach = min(small.box.DiagonalLength, big.box.DiagonalLength, CLEAR) + 1         # out that far, a hand can turn it
    steps = [s for s in (0.5, 1, 2, 3.5, 5, 8, 12, 18, 27, 40, 60, 90, 130) if s < reach]
    blocked = {n for n, q in enumerate(points) if big.surface.inside(tuple(q))}     # an overlap that was there before
    for s in steps:
        caught = [m for m in (q + way * s for n, q in enumerate(points) if n not in blocked) if big.surface.inside(tuple(m))]
        if len(caught) > 0.25 * len(points):
            return False
        if len(caught) > 0.02 * len(points) and sum(
                not big.surface.near(tuple(m), SNAP) for m in caught) > 0.02 * len(points):
            return False
    return True

def _way_out(small: Piece, big: Piece) -> Any | None:
    """A straight way out of the host: away from the faces that touch, along an axis, or slanting between two."""
    return small._cached(f"way out of {big.id}", lambda: _find_way_out(small, big))

def _find_way_out(small: Piece, big: Piece) -> Any | None:
    push = V(0, 0, 0)
    for face in sorted(small.shape.Faces, key=lambda f: -f.Area)[:MAX_FACES]:
        if _bbox_near(face.BoundBox, big.box, TOUCH):
            for q, n in _face_points(face):
                if big.surface.near(tuple(q), TOUCH + big.box.DiagonalLength / 4000):
                    push -= n * face.Area
    ways = [V(x, y, z) for x in (0, 1, -1) for y in (0, 1, -1) for z in (0, 1, -1) if (x, y, z) != (0, 0, 0)]
    for w in ways:
        w.normalize()
    if push.Length > 1e-6:
        push.normalize()
        ways = [push, *sorted(ways, key=lambda w: -w.dot(push))]
    return next((w for w in ways if _slides(small, big, w)), None)

def _dowels(small: Piece, big: Piece, lim: dict[str, float]) -> list[tuple[Any, Any, float]]:
    """Up to two places for dowels between two touching pieces: (point, axis into `big`, depth on each side)."""
    d = lim["dowel_d"]
    r = d / 2 + lim["wall"]
    faces = sorted((f for f in small.shape.Faces if f.Area >= (2 * r) ** 2), key=lambda f: -f.Area)[:MAX_FACES]
    found: list[tuple[Any, Any, float]] = []
    for region, normal in _regions(small, big)[:4]:
        for point in _spots(region, normal, d / 2 + SHOULDER)[:40]:
            for depth in (lim["dowel_depth"], 2.0, 1.5):
                if _has_room(small, point, normal * -1, r, depth) and _has_room(big, point, normal, r, depth):
                    found.append((point, normal, depth))
                    break
    tested = 120 if found else 0
    for face in faces:
        if not _bbox_near(face.BoundBox, big.box, TOUCH):
            continue
        for point, normal in _face_points(face):
            if tested > 120 or len(found) >= 8:
                break
            if not big.box.isInside(point):
                continue
            tested += 1
            if not big.surface.near((point.x, point.y, point.z), TOUCH + big.box.DiagonalLength / 4000):
                continue
            for depth in (lim["dowel_depth"], 2.0, 1.5):
                if _has_room(small, point, normal * -1, r, depth) and _has_room(big, point, normal, r, depth):
                    found.append((point, normal, depth))
                    break
    if not found:
        return []
    first = max(found, key=lambda f: f[2])
    rest = [f for f in found if (f[0] - first[0]).Length >= 2.5 * d + 2 * lim["wall"] and f[2] >= 1.5]
    return [first, max(rest, key=lambda f: (f[0] - first[0]).Length)] if rest else [first]

def _frame(normal: Any) -> tuple[Any, Any]:
    side = normal.cross(V(1, 0, 0))
    if side.Length < 0.1:
        side = normal.cross(V(0, 1, 0))
    side.normalize()
    return side, normal.cross(side)

def _on_face(face: Any, point: Any, normal: Any, r: float) -> bool:
    """Does a circle of radius r around the point lie on the face?"""
    side, other = _frame(normal)
    for s, t in ((1, 0), (-1, 0), (0, 1), (0, -1), (0.7, 0.7), (-0.7, 0.7), (0.7, -0.7), (-0.7, -0.7)):
        u, w = face.Surface.parameter(point + side * (r * s) + other * (r * t))
        if not face.isPartOfDomain(u, w):
            return False
    return True

def _flat_contacts(small: Piece, big: Piece) -> list[tuple[Any, list[tuple[Any, Any]], list[tuple[Any, Any]]]]:
    """Flat faces of `small` that lie on `big`: (face, its sample points, those of them that touch)."""
    reach = TOUCH + big.box.DiagonalLength / 4000
    faces = sorted((f for f in small.shape.Faces if isinstance(f.Surface, Part.Plane)), key=lambda f: -f.Area)[:MAX_FACES]
    out = []
    for face in faces:
        if not _bbox_near(face.BoundBox, big.box, TOUCH):
            continue
        points = _face_points(face)
        touching = [(q, n) for q, n in points if big.surface.near((q.x, q.y, q.z), reach)]
        if touching:
            out.append((face, points, touching))
    return out

def _d_shape(d: float, length: float, flat_at: float, point: Any, normal: Any, grip: float = 0.0) -> Any:
    """A round bar with one flat side, so that it goes in one way only; from `point` along `normal`.

    grip: how far three thin ribs stand out. They are a little wider than the hole and get crushed when the peg is
    pressed in, so it holds by friction whatever the printer makes of the gap."""
    bar = Part.makeCylinder(d / 2, length)
    if flat_at < d / 2:
        bar = bar.cut(Part.makeBox(d, 2 * d, length + 2, V(flat_at, -d, -1)))
    if grip > 0 and length > 1.4:
        for x, y in ((0, 1), (-1, 0), (0, -1)):
            at = d / 2 + grip - RIB / 2
            bar = bar.fuse(Part.makeCylinder(RIB / 2, length - 0.6, V(x * at, y * at, 0)))
    bar.Placement = App.Placement(point, App.Rotation(V(0, 0, 1), normal))
    return bar

def _peg(small: Piece, big: Piece, lim: dict[str, float]) -> dict[str, Any] | None:
    """A keyed peg on `small` and its socket in `big`; a second, round one where the face has room for it."""
    regions = _regions(small, big)[:6]
    contacts = _flat_contacts(small, big)
    gap = lim["hole_gap"]
    for scale in PEG_SIZES:
        d = scale * lim["dowel_d"]
        r = d / 2
        shared = [(c, [], [(q, n) for q in _spots(c, n, r + SHOULDER)[:40]]) for c, n in regions]
        for face, _points, touching in [*shared, *contacts]:
            spots = []
            for point, normal in touching:
                if not _on_face(face, point, normal, r + SHOULDER):
                    continue
                for depth in (lim["dowel_depth"], 2.0, 1.5):
                    if _has_room(big, point, normal, r + gap / 2 + lim["wall"], depth):
                        spots.append((point, normal, depth))
                        break
            if not spots:
                continue
            first = max(spots, key=lambda f: f[2])
            far = [f for f in spots if (f[0] - first[0]).Length >= 3 * d]
            chosen = [first, max(far, key=lambda f: (f[0] - first[0]).Length)] if far else [first]
            adds, cuts = [], []
            for n, (point, normal, depth) in enumerate(chosen):
                flat = 0.3 * d if n == 0 else d                       # the first peg is keyed, the second round
                adds.append(_d_shape(d, depth, flat, point - normal * 0.3, normal, gap / 2 + CRUSH))   # 0.3 short of the bottom
                cuts.append(_d_shape(d + gap, depth + 0.3, flat + gap / 2, point - normal * 0.3, normal))
            return {"type": "peg", "count": len(chosen), "d": round(d, 2), "depth": chosen[0][2], "adds": adds, "cuts": cuts,
                    "axes": [chosen[0][1]]}
    return None

def _tongue(small: Piece, big: Piece, lim: dict[str, float]) -> dict[str, Any] | None:
    """A contact too narrow for a peg but long: a strip along it on the piece, and a groove for it in the host."""
    for region, normal in _regions(small, big)[:4]:
        for inset in (lim["wall"], 0.5):
            try:
                strip = max(region.makeOffset2D(-inset).Faces, key=lambda f: f.Area, default=None)
                if strip is None or 2 * strip.Area / strip.Length < 0.8:
                    continue                                       # thinner than two lines of plastic
                wide = strip.makeOffset2D(lim["hole_gap"] / 2)
            except (Part.OCCError, RuntimeError, ValueError):
                continue
            edge = [q for e in strip.Edges for q in e.discretize(5)]
            for depth in (2.0, 1.5, 1.0):
                if not all(big.surface.inside(tuple(q + normal * h)) for q in edge for h in (0.3, depth + 0.6)):
                    continue
                add = strip.translated(normal * -0.2).extrude(normal * (depth + 0.2))
                hole = wide.translated(normal * -0.05).extrude(normal * (depth + 0.35))
                if add.isValid() and hole.isValid():
                    return {"type": "tongue", "count": 1, "depth": depth, "adds": [add], "cuts": [hole], "axes": [normal]}
    return None

def _post(small: Piece, big: Piece, lim: dict[str, float], reach: float = 0.0) -> dict[str, Any] | None:
    """Only curved faces or an edge meet, or there is a hair of air between the two: a round peg out of the middle of the
    piece into the host, wherever both have the material. reach: the widest gap it may cross."""
    near = TOUCH + big.box.DiagonalLength / 4000
    around = [q for face in sorted(small.shape.Faces, key=lambda f: -f.Area)[:MAX_FACES]
              if _bbox_near(face.BoundBox, big.box, TOUCH + reach) for q, _n in _face_points(face)]
    around += [V(*q) for q in small.surface.samples(1500)]
    box = App.BoundBox(big.box)
    box.enlarge(near + reach)
    around = [q for q in around if box.isInside(q)]
    for gap_between in (0.0, 0.25, 0.5, 0.75, 1.0):                    # as far as the two are apart
        points = [q for q in around if big.surface.near(tuple(q), near + gap_between)][:60] if gap_between <= reach else []
        if points:
            break
    else:
        return None
    points.insert(0, sum(points, V(0, 0, 0)) * (1 / len(points)))
    middle = small.box.Center
    gap = lim["hole_gap"]
    for scale in PEG_SIZES:
        d = scale * lim["dowel_d"]
        for point in points:
            ways = [V(0, 0, -1), V(0, 0, 1), V(0, -1, 0), V(0, 1, 0), V(-1, 0, 0), V(1, 0, 0)]
            if (point - middle).Length > 0.5:
                ways.insert(0, (point - middle).normalize())
            for way in ways:
                if not all(small.surface.inside(tuple(point - way * h)) for h in (0.3, 1.0, 1.8)):
                    continue
                side, other = _frame(way)
                root = point - way * 1.5
                if not all(small.surface.inside(tuple(root + s * (d / 2 * k))) for s in (side, other) for k in (1, -1)):
                    continue
                into = point + way * (gap_between + 0.05)
                for depth in (lim["dowel_depth"], 2.0, 1.5):
                    if _has_room(big, into, way, d / 2 + gap / 2 + 0.4, depth):
                        length = 1.5 + gap_between + depth
                        return {"type": "peg", "count": 1, "d": round(d, 2), "depth": depth, "axes": [way],
                                "adds": [_d_shape(d, length, d, root, way, gap / 2 + CRUSH)],
                                "cuts": [_d_shape(d + gap, gap_between + depth + 1.3, d, point - way * 1.0, way)]}
    return None

def _pocket(small: Piece, big: Piece, lim: dict[str, float]) -> dict[str, Any] | None:
    """A flat face too small for a peg: the piece gets a foot of its own outline and the host a pocket for it."""
    for face, points, touching in _flat_contacts(small, big):
        if len(touching) < len(points) or face.Area < 3.0:
            continue                                                   # the whole face has to sit on the host
        normal = touching[0][1]
        for depth in (1.0, 0.6):
            deep = [q + normal * (depth + 0.3) for q, _ in points]
            if not all(big.surface.inside((q.x, q.y, q.z)) for q in deep):
                continue
            try:
                foot = face.extrude(normal * depth)
                wide = face.makeOffset2D(lim["hole_gap"] / 2)
                wide.translate(normal * -0.05)
                hole = wide.extrude(normal * (depth + lim["hole_gap"] / 2 + 0.05))
            except (Part.OCCError, RuntimeError, ValueError):
                continue
            if foot.isValid() and hole.isValid() and hole.Volume > foot.Volume:
                return {"type": "pocket", "count": 1, "depth": depth, "adds": [foot], "cuts": [hole], "axes": [], "way": normal}
    return None

def _seat(small: Piece, big: Piece, lim: dict[str, float]) -> dict[str, Any] | None:
    """A piece that sits in the host, held sideways over some depth, is located by its shape; the host gets the gap."""
    reach = TOUCH + big.box.DiagonalLength / 4000
    total = held = 0.0
    touched: list[tuple[Any, Any, float]] = []
    for face in sorted(small.shape.Faces, key=lambda f: -f.Area)[:MAX_FACES]:
        points = _face_points(face)
        if not points:
            continue
        share = face.Area / len(points)
        total += face.Area
        if not _bbox_near(face.BoundBox, big.box, TOUCH):
            continue
        for q, n in points:
            if big.surface.near((q.x, q.y, q.z), reach):
                held += share
                touched.append((q, n, share))
    if total <= 0 or held < SEAT_SHARE * total:
        return None
    some = touched[::max(1, len(touched) // 60)]
    free = [(n, share) for _q, n, share in touched if not any(n.dot(m) < -0.5 for _p, m, _s in some)]
    if free:                                                           # a pocket: the faces nothing presses against are its bottom
        main = V(0, 0, 0)
        for n, share in free:
            main += n * share
        if main.Length < 1e-9:
            return None
        main.normalize()
        along = [q.dot(main) for q, n, _share in touched if abs(n.dot(main)) < 0.5]     # contact on the sides
        if not along or max(along) - min(along) < SEAT_DEPTH:
            return None                                                # it lies on the host, it does not sit in it
    out: dict[str, Any] = {"type": "seat", "count": 1, "adds": [], "cuts": [], "tight": True}
    if len(small.shape.Faces) <= SEAT_FACES:
        box = small.box
        mid = box.Center
        grow = App.Matrix()
        for k, length in enumerate((box.XLength, box.YLength, box.ZLength)):
            f = 1 + lim["hole_gap"] / max(length, 0.1)
            setattr(grow, f"A{k + 1}{k + 1}", f)
            setattr(grow, f"A{k + 1}4", mid[k] * (1 - f))
        try:
            wide = small.shape.transformGeometry(grow)
        except (Part.OCCError, RuntimeError, ValueError):
            wide = None
        if wide is not None and wide.isValid() and wide.Volume > small.volume:
            out.update(cuts=[wide], tight=False)
    return out

def _why(lang: str, key: str) -> str:
    return {"mesh": _say(lang, "Netzteil: lässt sich nicht schneiden", "a mesh part: it cannot be cut"),
            "none": _say(lang, "zu wenig Material für einen Zapfen, eine Nut oder eine Tasche", "too little material for a peg, a groove or a pocket"),
            "glue": _say(lang, "Kleben gewählt", "glue was chosen"),
            "failed": _say(lang, "der Zapfen ließ sich nicht schneiden", "the peg could not be cut"),
            "no_way": _say(lang, "kein gerader Weg hinein gefunden", "no straight way in was found"),
            "apart": _say(lang, "berührt kein anderes Teil", "touches no other part")}[key]

def _rest(small: Piece, big: Piece, _lim: dict[str, float]) -> dict[str, Any] | None:
    """A lid or roof on an edge too narrow for any plug, or something that stands on a floor: it lies there by its
    weight and comes off again."""
    for upper, lower in ((small, big), (big, small)):
        reach = TOUCH + lower.box.DiagonalLength / 4000 + HAIR
        area = 0.0
        for face in sorted(upper.shape.Faces, key=lambda f: -f.Area)[:MAX_FACES]:
            points = _face_points(face) if _bbox_near(face.BoundBox, lower.box, reach) else []
            on = [q for q, n in points if n.z < -0.9 and lower.surface.near(tuple(q), reach)]
            area += face.Area * len(on) / max(len(points), 1)
        area = max(area, sum(c.Area for c, n in _regions(upper, lower) if n.z < -0.9))
        if area >= 50:
            break
    else:
        return None
    if _way_out(small, big) is None:                 # lying on something inside the host is no way to get there
        return None
    return {"type": "rest", "count": 1, "adds": [], "cuts": [], "axes": []}

def _hooked(small: Piece, big: Piece, _lim: dict[str, float]) -> dict[str, Any] | None:
    """The model brings its own hold, such as hooks in slots: held from two sides, with a way out."""
    reach = TOUCH + big.box.DiagonalLength / 4000 + HAIR
    held = [n for face in sorted(small.shape.Faces, key=lambda f: -f.Area)[:MAX_FACES * 2]
            if _bbox_near(face.BoundBox, big.box, reach) for q, n in _face_points(face) if big.surface.near(tuple(q), reach)]
    if len(held) < 4 or all(n.dot(held[0]) > 0.5 for n in held) or _way_out(small, big) is None:
        return None
    return {"type": "hook", "count": 1, "adds": [], "cuts": [], "axes": []}

def _ladder(small: Piece, big: Piece, lim: dict[str, float], thick: bool) -> Iterator[dict[str, Any]]:
    """Every plug joint the two allow, the best first, each worked out only when it is asked for.

    A joint counts only when the piece can be pushed in along it: a seat needs some straight way out of the host, a peg
    the way it points."""
    for make in (_seat, _tongue, _peg, _pocket, _post) if thick else (_seat, _peg, _tongue, _pocket, _post):
        found = make(small, big, lim)
        if not found:
            continue
        way = found.pop("way", None) or next(iter(found.get("axes", [])), None)
        if _way_out(small, big) is not None if way is None else _slides(small, big, way * -1):
            yield found

def _plugs(small: Piece, big: Piece, lim: dict[str, float]) -> bool:
    """Is there any way to put the two together without glue?"""
    spots = _dowels(small, big, lim)
    return bool(spots and _slides(small, big, spots[0][1] * -1)) or next(_ladder(small, big, lim, False), None) is not None \
        or (_hooked(small, big, lim) or _rest(small, big, lim)) is not None

def _watertight(shape: Any) -> bool:
    from .writers import _closed, _mesh

    return _closed(_mesh(shape, 0.1))

def _bridge(uid: str, hosts: list[str], units: dict[str, list[Piece]], lim: dict[str, float],
            ) -> tuple[dict[str, Any], list[tuple[Piece, Any]], dict[str, Any]] | None:
    """A print that touches nothing but stands a hair away from one: a post across the gap."""
    for host in hosts:
        for small in units[uid]:
            for big in units[host]:
                if small.shape is None or big.shape is None or not _bbox_near(small.box, big.box, NEARLY):
                    continue
                found = _post(small, big, lim, NEARLY)
                if found:
                    joint = {"a": host, "b": uid, "a_objects": units[host][0].labels, "b_objects": units[uid][0].labels}
                    adds, cuts, axes = found.pop("adds"), found.pop("cuts"), found.pop("axes")
                    joint.update(found)
                    return joint, [], {"joint": joint, "small": small, "big": big, "adds": adds, "cuts": cuts,
                                       "axes": axes, "more": iter(())}
    return None

def _join(uid: str, host: str, units: dict[str, list[Piece]], touching: set[frozenset[str]], join: str,
          lim: dict[str, float], lang: str, warn: list[str],
          ) -> tuple[dict[str, Any], list[tuple[Piece, Any]], dict[str, Any] | None]:
    """The joint of one print to one host: (joint, dowel holes as (piece, hole), pegs and pockets still to cut)."""
    pairs = [(b, a) for a in units[host] for b in units[uid] if frozenset((a.id, b.id)) in touching]
    pairs.sort(key=lambda pair: -min(pair[0].volume, pair[1].volume))
    joint: dict[str, Any] = {"a": host, "b": uid, "a_objects": units[host][0].labels, "b_objects": units[uid][0].labels,
                             "type": "glue", "count": 0, "why": _why(lang, "glue" if join != "pins" else "none")}
    for small, big in pairs if join == "pins" else []:
        if small.shape is None or big.shape is None:
            joint["why"] = _why(lang, "mesh")
            continue
        box = small.box
        thick = min(box.XLength, box.YLength, box.ZLength) >= BIG_PART
        if thick:
            lo, hi = (small, big) if small.volume <= big.volume else (big, small)
            spots = _dowels(lo, hi, lim)
            if spots and _slides(lo, hi, spots[0][1] * -1):
                holes = []
                for point, normal, depth in spots:
                    hole = Part.makeCylinder((lim["dowel_d"] + lim["hole_gap"]) / 2, 2 * depth + 0.6,
                                             point - normal * (depth + 0.3), normal)
                    holes += [(small, hole), (big, hole)]
                joint.update(type="dowel", count=len(spots), depth=spots[0][2], lengths=[2 * s[2] for s in spots])
                joint.pop("why")
                return joint, holes, None
        ladder = _ladder(small, big, lim, thick)
        found = next(ladder, None) or _hooked(small, big, lim) or _rest(small, big, lim)
        if found:
            adds, cuts, axes = found.pop("adds"), found.pop("cuts"), found.pop("axes", [])
            joint.update(found)
            joint.pop("why")
            return joint, [], {"joint": joint, "small": small, "big": big, "adds": adds, "cuts": cuts, "axes": axes, "more": ladder}
    solid = [(s, b) for s, b in pairs if s.shape is not None and b.shape is not None]
    if join == "pins" and solid and _way_out(*solid[0]) is None:            # glue is no answer when it does not go in
        joint["type"] = "check"
        joint["why"] = _why(lang, "no_way")
        warn.append(_say(lang, f"{joint['b_objects'][0]}: kein gerader Weg hinein gefunden. Prüfe vor dem Druck, ob es sich "
                               "hineinkippen lässt.", f"{joint['b_objects'][0]}: no straight way in was found. Check before "
                               "printing that it can be tilted in."))
    return joint, [], None

def _loose(uid: str, units: dict[str, list[Piece]], lang: str) -> dict[str, Any]:
    return {"a": uid, "b": uid, "a_objects": [], "b_objects": units[uid][0].labels, "type": "loose", "count": 0,
            "why": _why(lang, "apart")}

def _take(found: tuple[dict[str, Any], list[tuple[Piece, Any]], dict[str, Any] | None], lengths: list[float],
          pending: list[dict[str, Any]]) -> dict[str, Any]:
    """A joint that was chosen: its dowel holes go onto the pieces, its pegs and pockets wait to be cut."""
    joint, holes, job = found
    for piece, hole in holes:
        piece.cuts.append(hole)
    lengths += joint.pop("lengths", [])
    if job and (job["adds"] or job["cuts"]):
        pending.append(job)
    return joint

def _grown(shape: Any, add: Any) -> Any | None:
    try:
        out = shape.fuse(add)
    except Part.OCCError:
        return None
    if not out.isValid() or not out.Solids or len(out.Solids) > len(shape.Solids):
        return None
    if not shape.Volume - 1e-6 <= out.Volume <= shape.Volume + add.Volume + 1e-6:
        return None
    try:
        clean = out.removeSplitter()
        return clean if clean.isValid() and abs(clean.Volume - out.Volume) < 1e-3 else out
    except Part.OCCError:
        return out

def _taken(shape: Any, tool: Any) -> Any | None:
    try:
        out = shape.cut(tool)
    except Part.OCCError:
        return None
    if not out.isValid() or not out.Solids or not CUT_KEEPS * shape.Volume <= out.Volume <= shape.Volume + 1e-6:
        return None
    return out

def _sockets(big: Piece, jobs: list[dict[str, Any]], tight: bool) -> list[dict[str, Any]]:
    """Cut the sockets of all these joints at once. When that fails, each half is tried by itself, down to the one that
    is to blame: the others are not cut one by one. Answers with the joints that cannot be cut."""
    host = _taken(big.shape, [t for job in jobs for t in job["cuts"]])
    if host is not None and (not tight or _watertight(host)):
        big.shape = host
        return []
    if len(jobs) == 1:
        return jobs
    half = len(jobs) // 2
    return _sockets(big, jobs[:half], tight) + _sockets(big, jobs[half:], tight)

def _apply_joints(pending: list[dict[str, Any]], lang: str, sockets: bool = True) -> None:
    """Sockets and pockets out of the hosts, then pegs and feet onto the small pieces.

    A host with many sockets is cut with a batch of them at a time, which is far quicker on a big part. A joint
    that cannot be cut is replaced by the next kind that can.
    sockets=False leaves the hosts whole: for the plan, where only the sizes of the parts count."""
    failed: list[dict[str, Any]] = []

    def fail(job: dict[str, Any]) -> None:
        job["failed"] = True
        failed.append(job)

    def another(job: dict[str, Any]) -> None:
        joint, small, big = job["joint"], job["small"], job["big"]
        for key in ("tight", "d", "depth"):
            joint.pop(key, None)
        for found in job["more"]:
            host, piece = big.shape, small.shape
            for tool in found["cuts"]:
                host = _taken(host, tool) if host is not None else None
            for add in found["adds"]:
                piece = _grown(piece, add) if piece is not None else None
            if host is None or piece is None or not _watertight(host) or not _watertight(piece):
                continue
            big.shape, small.shape = host, piece
            small.pegs += found.pop("axes", [])
            joint.update({k: v for k, v in found.items() if k not in ("adds", "cuts")})
            return
        joint.update(type="glue", count=0, why=_why(lang, "failed"))

    by_host: dict[int, list[dict[str, Any]]] = {}
    for job in pending:
        if job["cuts"] and sockets:
            by_host.setdefault(id(job["big"]), []).append(job)
    for group in by_host.values():
        tight = _watertight(group[0]["big"].shape)                     # then it has to stay so
        for n in range(0, len(group), BATCH):
            for job in _sockets(group[0]["big"], group[n:n + BATCH], tight):
                fail(job)
    for job in pending:
        if job.get("failed") or not job["adds"]:
            continue
        piece = job["small"].shape
        for add in job["adds"]:
            piece = _grown(piece, add) if piece is not None else None
        if piece is None:
            fail(job)
        else:
            job["small"].shape = piece
            job["small"].pegs += job.get("axes", [])
    for job in failed:
        another(job)

def _drop_dust(pieces: list[Piece]) -> None:
    """Booleans can leave solids of no size; a slicer sees them as floating parts."""
    for p in pieces:
        if p.shape is None or len(p.shape.Solids) < 2:
            continue
        keep = [q for q in p.shape.Solids if q.Volume >= DUST]
        if keep and len(keep) < len(p.shape.Solids):
            p.shape = keep[0] if len(keep) == 1 else Part.makeCompound(keep)

def _apply_cuts(pieces: list[Piece], warn: list[str], lang: str) -> None:
    for p in pieces:
        if not p.cuts or p.shape is None:
            continue
        before = p.shape.Volume
        out = p.shape
        for tool in p.cuts:
            try:
                n = out.cut(tool)
            except Part.OCCError:
                n = None
            if n is None or not n.Solids or not n.isValid() or n.Volume < CUT_KEEPS * before:
                warn.append(_say(lang, f"{p.labels[0]}: ein Loch ließ sich nicht schneiden, bitte nachbohren.",
                                 f"{p.labels[0]}: one hole could not be cut, please drill it."))
                continue
            out = n
        p.shape = out
