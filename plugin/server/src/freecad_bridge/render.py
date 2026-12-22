"""Pictures of a model for Claude to judge, drawn by the bridge itself: numpy and Pillow, no other program.

FreeCAD's viewport lights everything from the camera, so recesses, seams and dark parts look flat: a black
honeycomb on a black panel is one black patch. Here one light casts shadows, narrow places darken, dark
colours are lifted a little and creases get a line. The user's camera and selection are not touched.
"""

from __future__ import annotations

import io
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

SQUARE = 1 << 21                       # pixels tested at once
MAX_TRIANGLES = 1_000_000
VIEWS = {  # name: the direction towards the viewer, what is up
    "Isometric": ((1.0, -1.0, 0.8), (0, 0, 1)), "Isometric rear": ((-1.0, 1.0, 0.8), (0, 0, 1)),
    "Front": ((0, -1, 0), (0, 0, 1)), "Rear": ((0, 1, 0), (0, 0, 1)), "Right": ((1, 0, 0), (0, 0, 1)),
    "Left": ((-1, 0, 0), (0, 0, 1)), "Top": ((0, 0, 1), (0, 1, 0)), "Bottom": ((0, 0, -1), (0, -1, 0)),
}

# Runs in FreeCAD: writes the triangles of the wanted (or all visible) objects as raw numbers.
EXPORT_CODE = """
import json as _json, os as _os
from array import array as _array
_wanted = {names!r}
_containers = ("App::Part", "Assembly::AssemblyObject", "App::DocumentObjectGroup")
def _shown(_o):
    while _o is not None:
        if not getattr(_o, "Visibility", True):
            return False
        _o = _o.getParentGeoFeatureGroup() if hasattr(_o, "getParentGeoFeatureGroup") else None
    return True
def _in_body(_o):
    _p = _o.getParentGeoFeatureGroup() if hasattr(_o, "getParentGeoFeatureGroup") else None
    return _p is not None and _p.TypeId == "PartDesign::Body"
_things, _box = [], None
for _o in ([doc.getObject(_n) for _n in _wanted] if _wanted else doc.Objects):
    if _o is None or _o.TypeId in _containers or (not _wanted and (not _shown(_o) or _in_body(_o))):
        continue
    _mesh = _o.TypeId.startswith("Mesh::")
    _has = hasattr(_o, "Shape") or _o.TypeId.startswith("App::Link")
    _s = _o.Mesh if _mesh else Part.getShape(_o) if _has else None
    if _s is None or (not _mesh and (_s.isNull() or not _s.Faces)):
        continue
    _move = App.Placement()
    if hasattr(_o, "getGlobalPlacement") and hasattr(_o, "Placement"):
        _move = _o.getGlobalPlacement().multiply(_o.Placement.inverse())
    if not _move.isIdentity():
        _s = _s.copy()
        _s.Placement = _move.multiply(_s.Placement)
    _things.append((_o, _mesh, _s))
    _b = _s.BoundBox
    if _box is None:
        _box = App.BoundBox(_b)
    else:
        _box.add(_b)
_items = []
_fine = max(0.005, min(1.0, _box.DiagonalLength / 1600.0)) if _box else 0.1
_count = sum(_s.CountFacets for _o, _m, _s in _things if _m)
if _count > {limit}:
    raise ValueError("too many triangles")
for _k, (_o, _mesh, _s) in enumerate(_things):
    _vo = getattr(_o.getLinkedObject(True) if hasattr(_o, "getLinkedObject") else _o, "ViewObject", None)
    _mats = list(getattr(_vo, "ShapeAppearance", None) or [])
    _cols = [tuple(_m.DiffuseColor)[:3] for _m in _mats] or [tuple(getattr(_vo, "ShapeColor", (0.8, 0.8, 0.8)))[:3]]
    if _mesh:
        _chunks = [_s.Topology]
    else:
        _s.tessellate(_fine)
        _chunks = [_f.tessellate(_fine) for _f in _s.Faces] if len(_s.Faces) <= 6000 else [_s.tessellate(_fine)]
    _count += 0 if _mesh else sum(len(_t) for _v, _t in _chunks)
    if _count > {limit}:                   # stop here: meshing the rest would only keep FreeCAD busy
        raise ValueError("too many triangles")
    if len(_cols) != len(_chunks):
        _cols = _cols[:1] * len(_chunks)
    _pts, _tri, _sizes, _at = _array("d"), _array("i"), [], 0
    for _v, _t in _chunks:
        _pts.extend(_c for _p in _v for _c in (_p[0], _p[1], _p[2]))
        _tri.extend(_i + _at for _q in _t for _i in _q)
        _at += len(_v)
        _sizes.append(len(_t))
    _base = _os.path.join({out!r}, "m%d" % _k)
    with open(_base + ".pts", "wb") as _fh:
        _pts.tofile(_fh)
    with open(_base + ".tris", "wb") as _fh:
        _tri.tofile(_fh)
    _items.append({{"base": _base, "sizes": _sizes, "colors": [[float(_c) for _c in _q] for _q in _cols],
                   "transparency": float(getattr(_vo, "Transparency", 0) or 0) / 100.0, "smooth": _mesh}})
with open(_os.path.join({out!r}, "items.json"), "w") as _fh:      # a result would be cut after 50 faces
    _json.dump(_items, _fh)
_result = len(_items)
"""


def _unit(v: Any) -> np.ndarray:
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def corner_normals(verts: np.ndarray, tris: np.ndarray, crease_deg: float | None = None) -> np.ndarray:
    """A normal per triangle corner, smooth over shared vertices; flat where the crease is sharper."""
    p = verts[tris]
    flat = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])          # its length weighs by area
    total = np.zeros_like(verts)
    for k in range(3):
        for axis in range(3):
            total[:, axis] += np.bincount(tris[:, k], flat[:, axis], len(verts))
    smooth, flat = _unit(total)[tris], np.repeat(_unit(flat)[:, None], 3, axis=1)
    if crease_deg is None:
        return smooth
    sharp = (smooth * flat).sum(axis=2) < math.cos(math.radians(crease_deg))
    return np.where(sharp[..., None], flat, smooth)


def read(folder: str) -> dict[str, np.ndarray]:
    """The scene EXPORT_CODE wrote into a folder."""
    return load(json.loads((Path(folder) / "items.json").read_text(encoding="utf-8")))


def load(items: list[dict[str, Any]]) -> dict[str, np.ndarray]:
    """The parts as one scene: corners, normals, colour and transparency per triangle."""
    points, normals, colors, clear, part = [], [], [], [], []
    for n, it in enumerate(items):
        verts = np.fromfile(Path(it["base"] + ".pts"), dtype="<f8").reshape(-1, 3)
        tris = np.fromfile(Path(it["base"] + ".tris"), dtype="<i4").reshape(-1, 3)
        if not len(tris):
            continue
        points.append(verts[tris])
        normals.append(corner_normals(verts, tris, 40.0))
        colors.append(np.repeat(np.asarray(it["colors"], float).reshape(-1, 3), it["sizes"], axis=0))
        clear.append(np.full(len(tris), float(it.get("transparency") or 0.0)))
        part.append(np.full(len(tris), n))
    if not points:
        raise ValueError("nothing to draw")
    scene = {"points": np.concatenate(points), "normals": np.concatenate(normals), "colors": np.concatenate(colors),
             "clear": np.concatenate(clear), "part": np.concatenate(part)}
    if len(scene["points"]) > MAX_TRIANGLES:
        raise ValueError("too many triangles")
    return scene


def extent(scene: dict[str, np.ndarray]) -> list[float]:
    """Size and centre in mm, from the triangles: FreeCAD's BoundBox of a spline body also counts its poles."""
    low, high = scene["points"].min(axis=(0, 1)), scene["points"].max(axis=(0, 1))
    return [round(float(v), 2) for v in (*(high - low), *((low + high) / 2))]


def rasterize(xy: np.ndarray, depth: np.ndarray, size: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
    """The nearest triangle (-1: none) and its depth per pixel; corners in pixels, a larger depth is nearer.
    Triangles of similar extent are tested together, so there is no loop over triangles."""
    w, h = size
    zbuf, ids = np.full(w * h, -np.inf), np.full(w * h, -1, np.int64)
    low = np.maximum(np.ceil(xy.min(axis=1) - .5), 0).astype(int)
    high = np.minimum(np.floor(xy.max(axis=1) - .5), (w - 1, h - 1)).astype(int)
    a, b, c = xy[:, 0], xy[:, 1], xy[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    extent = high - low + 1
    keep = np.flatnonzero((extent > 0).all(axis=1) & (np.abs(area) > 1e-9))
    power = np.ceil(np.log2(extent[keep])).astype(int)
    for pw, ph in np.unique(power, axis=0):
        group = keep[(power == (pw, ph)).all(axis=1)]
        gy, gx = (g.ravel() for g in np.mgrid[0:1 << ph, 0:1 << pw])
        step = max(1, SQUARE // len(gx))
        for start in range(0, len(group), step):
            t = group[start:start + step]
            px, py = low[t, 0, None] + gx, low[t, 1, None] + gy
            x, y = px + .5, py + .5
            w0 = ((b[t, 0, None] - x) * (c[t, 1, None] - y) - (b[t, 1, None] - y) * (c[t, 0, None] - x)) / area[t, None]
            w1 = ((c[t, 0, None] - x) * (a[t, 1, None] - y) - (c[t, 1, None] - y) * (a[t, 0, None] - x)) / area[t, None]
            w2 = 1 - w0 - w1
            inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6) & (px < w) & (py < h)
            row, col = np.nonzero(inside)
            if not len(row):
                continue
            tri = t[row]
            z = w0[row, col] * depth[tri, 0] + w1[row, col] * depth[tri, 1] + w2[row, col] * depth[tri, 2]
            at = py[row, col] * w + px[row, col]
            np.maximum.at(zbuf, at, z)
            won = z == zbuf[at]
            ids[at[won]] = tri[won]
    return ids, zbuf


def _frame(towards: Any, up: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    view = _unit(towards)
    right = _unit(np.cross(np.asarray(up, float), view))
    return right, np.cross(view, right), view


def _blur(img: np.ndarray, radius: int) -> np.ndarray:
    for axis in (0, 1):
        pad = [(radius + 1, radius) if k == axis else (0, 0) for k in range(2)]
        total = np.cumsum(np.pad(img, pad, mode="edge"), axis=axis)
        n = total.shape[axis]
        img = (np.take(total, range(2 * radius + 1, n), axis) - np.take(total, range(n - 2 * radius - 1), axis)) \
            / (2 * radius + 1)
    return img


def _lit(points: np.ndarray, corners: np.ndarray, light: np.ndarray, normal: np.ndarray) -> np.ndarray:
    """Share of the light that reaches each point: a depth picture from the light, softly compared."""
    right, up, _ = _frame(light, (0, 0, 1) if abs(light[2]) < .95 else (0, 1, 0))
    flat = np.stack((corners @ right, corners @ up), axis=2)
    low, high = flat.min(axis=(0, 1)), flat.max(axis=(0, 1))
    side = 1100
    scale = (side - 8) / max(float((high - low).max()), 1e-9)
    _ids, zbuf = rasterize((flat - low) * scale + 4, corners @ light, (side, side))
    lifted = points + normal * (1.5 / scale)
    x, y, z = (lifted @ right - low[0]) * scale + 4, (lifted @ up - low[1]) * scale + 4, lifted @ light
    share = np.zeros(len(points))
    taps = [(i, j) for i in (-2, 0, 2) for j in (-2, 0, 2)]
    for i, j in taps:
        at = np.clip((y + j).astype(int), 0, side - 1) * side + np.clip((x + i).astype(int), 0, side - 1)
        share += zbuf[at] <= z + 2.5 / scale
    return share / len(taps)


def _shade(scene: dict[str, np.ndarray], ids: np.ndarray, xy: np.ndarray, frame: tuple[np.ndarray, ...],
           size: tuple[int, int], light: np.ndarray, casters: np.ndarray) -> np.ndarray:
    """Colour (0..1) of the pixels that show a triangle."""
    w, _h = size
    at = np.flatnonzero(ids >= 0)
    t = ids[at]
    p = np.stack((at % w + .5, at // w + .5), axis=1)
    a, b, c = xy[t, 0], xy[t, 1], xy[t, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    w0 = ((b[:, 0] - p[:, 0]) * (c[:, 1] - p[:, 1]) - (b[:, 1] - p[:, 1]) * (c[:, 0] - p[:, 0])) / area
    w1 = ((c[:, 0] - p[:, 0]) * (a[:, 1] - p[:, 1]) - (c[:, 1] - p[:, 1]) * (a[:, 0] - p[:, 0])) / area
    weights = np.stack((w0, w1, 1 - w0 - w1), axis=1)[..., None]
    normal = _unit((scene["normals"][t] * weights).sum(axis=1))
    point = (scene["points"][t] * weights).sum(axis=1)
    view = frame[2]
    normal *= np.where(normal @ view < 0, -1.0, 1.0)[:, None]         # both sides of an open surface show
    key = np.clip(normal @ light, 0, 1) * _lit(point, scene["points"][casters], light, normal)
    sky = .5 + .5 * normal[:, 2]
    head = np.clip(normal @ view, 0, 1)
    gloss = np.clip(normal @ _unit(light + view), 0, 1) ** 40 * key
    base = .13 + .87 * np.clip(scene["colors"][t], 0, 1)              # black keeps some shape
    color = base * (.20 + .16 * sky + .24 * head + .58 * key)[:, None] + .16 * gloss[:, None]
    return np.concatenate((color, normal), axis=1)


def draw(scene: dict[str, np.ndarray], view: str, size: tuple[int, int] = (480, 360)) -> dict[str, Any]:
    """One orthographic picture, fitted: {"label", "png", "camera"} with the camera as FreeCAD writes it."""
    towards, up = VIEWS[view]
    frame = _frame(towards, up)
    right, top, back = frame
    w, h = size[0] * 2, size[1] * 2                                   # drawn double, then halved
    corners = scene["points"]
    x, y, depth = corners @ right, corners @ top, corners @ back
    middle = ((x.min() + x.max()) / 2, (y.min() + y.max()) / 2)
    scale = min((w - 56) / max(float(np.ptp(x)), 1e-9), (h - 72) / max(float(np.ptp(y)), 1e-9))
    xy = np.stack(((x - middle[0]) * scale + w / 2, h / 2 - (y - middle[1]) * scale), axis=2)
    light = _unit(back * .75 + top * .75 - right * .55)
    solid = np.flatnonzero(scene["clear"] < .02)
    see = np.flatnonzero(scene["clear"] >= .02)
    img = np.ones((h * w, 3))
    if len(solid):
        ids, zbuf = rasterize(xy[solid], depth[solid], (w, h))
        ids = np.where(ids >= 0, solid[ids], -1)
        hit = ids >= 0
        shaded = _shade(scene, ids, xy, frame, (w, h), light, solid)
        img[hit] = shaded[:, :3]
        z = np.where(hit, zbuf, float(depth.min()) - .02 * float(np.ptp(depth)) - 1e-6).reshape(h, w) * scale
        dark = np.zeros((h, w))                                       # narrow places: nearer than their surroundings
        for radius in (4, 12, 32):
            dark += np.clip((_blur(z, radius) - z) / (radius * .9), 0, 1)
        img *= (1 - .42 * np.clip(dark, 0, 1).ravel() * hit)[:, None]
        normal = np.zeros((h * w, 3))
        normal[hit] = shaded[:, 3:]
        normal = normal.reshape(h, w, 3)
        part = np.where(hit, scene["part"][ids], -1).reshape(h, w)
        line = np.zeros((h, w), bool)
        for axis in (0, 1):
            cut = [slice(None), slice(None)]
            here, there = list(cut), list(cut)
            here[axis], there[axis] = slice(0, -1), slice(1, None)
            m, n = tuple(here), tuple(there)
            both = (part[m] >= 0) & (part[n] >= 0)
            line[m] |= (both & ((normal[m] * normal[n]).sum(axis=2) < .72)) | (part[m] != part[n])
        tone = img.reshape(h, w, 3)
        bright = tone.mean(axis=2, keepdims=True) > .30               # a dark line on light, a light one on dark
        tone[line] = np.where(bright, tone * .35, tone * .5 + .30)[line]
        img = tone.reshape(-1, 3)
    else:
        zbuf = np.full(h * w, -np.inf)
    if len(see):
        ids, front = rasterize(xy[see], depth[see], (w, h))
        ids = np.where((ids >= 0) & (front > zbuf), see[ids], -1)
        hit = ids >= 0
        if hit.any():
            shaded = _shade(scene, ids, xy, frame, (w, h), light, solid if len(solid) else see)
            keep = scene["clear"][ids[hit]][:, None]
            img[hit] = img[hit] * keep + shaded[:, :3] * (1 - keep)
    small = np.clip(img, 0, 1).reshape(h // 2, 2, w // 2, 2, 3).mean(axis=(1, 3))
    data = io.BytesIO()
    Image.fromarray((small ** (1 / 1.15) * 255).astype(np.uint8)).save(data, "PNG")
    return {"label": view, "png": data.getvalue(), "camera": _camera(frame, h / scale)}


def draw_views(scene: dict[str, np.ndarray], views: list[str],
               size: tuple[int, int] = (480, 360)) -> list[dict[str, Any]]:
    """Several pictures, drawn side by side in threads: numpy leaves Python's lock while it computes."""
    with ThreadPoolExecutor(max_workers=min(4, len(views))) as pool:
        return list(pool.map(lambda view: draw(scene, view, size), views))


def _camera(frame: tuple[np.ndarray, ...], height: float) -> str:
    """Height and orientation in the words of FreeCAD's getCamera(), which the view sheet reads."""
    m = np.stack(frame, axis=1)
    values, vectors = np.linalg.eig(m)
    axis = np.real(vectors[:, np.argmin(np.abs(values - 1))])
    twist = np.array((m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1]))
    angle = math.atan2(float(twist @ axis), float(np.trace(m)) - 1)
    return f"height {height}\norientation {axis[0]} {axis[1]} {axis[2]} {angle}\n"
