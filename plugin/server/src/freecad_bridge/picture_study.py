"""Reading a reference picture closely (local, no network): what is dark, small, raised or recessed.

- overview: the picture with lettered tiles and what each tile can and cannot show.
- close_up: one part from the original pixels, enlarged: as it is, evenly lit, as a pure detail view and,
  when the direction of the light is known, as a guess of heights. Places without information are hatched:
  brightening them would show traces of the file's compression as if they were shapes.
- save_features / load_features: the list of details read from a picture, kept by the picture's content, so
  it survives a compacted chat and the finished model can be checked against it.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import platforms
from .imaging import _fit, _open

MAX_EDGE = 2400                 # Claude sees up to 2576 px and 4784 patches of 28 px; more would be shrunk
MAX_PATCHES = 4200
MAX_ENLARGE = 4.0
OVERVIEW = 1568
KEEP = 300                      # feature lists
LIGHTS = {"top-left": (-.7, .7), "top": (0., 1.), "top-right": (.7, .7), "left": (-1., 0.), "right": (1., 0.),
          "bottom-left": (-.7, -.7), "bottom": (0., -1.), "bottom-right": (.7, -.7)}
SHAPES = ("raised", "recessed", "flat", "unclear")
EVIDENCE = ("shading", "height guess", "highlight edge", "cast shadow", "occlusion", "outline", "second picture",
            "known object")
ASK = ("what is still unclear after the close-ups: look for another one, or ask the user for a photo of that part, "
       "closer, sharp, with light from one side")


# ---------- numbers

def _rgb(img: Image.Image) -> np.ndarray:
    """0..1; transparent pixels on white, 16-bit pictures scaled down."""
    if img.mode.startswith("I") or img.mode == "F":
        a = np.asarray(img, dtype=float)
        a = a / max(float(a.max()), 1.0)
        return np.repeat(a[..., None], 3, axis=2)
    rgba = np.asarray(img.convert("RGBA"), dtype=float) / 255
    return rgba[..., :3] * rgba[..., 3:] + 1 - rgba[..., 3:]


def _light(rgb: np.ndarray) -> np.ndarray:
    return rgb @ np.array([.299, .587, .114])


def _box(a: np.ndarray, r: int) -> np.ndarray:
    k = 2 * r + 1
    p = np.pad(a, ((r + 1, r), (r + 1, r)), mode="edge").cumsum(0).cumsum(1)
    return (p[k:, k:] - p[:-k, k:] - p[k:, :-k] + p[:-k, :-k]) / k ** 2


def _smooth(a: np.ndarray, r: int, eps: float) -> np.ndarray:
    """Smooths small differences and keeps strong edges (guided filter)."""
    mean = _box(a, r)
    var = np.maximum(_box(a * a, r) - mean * mean, 0)
    k = var / (var + eps)
    return _box(k, r) * a + _box(mean * (1 - k), r)


def _image(a: np.ndarray) -> Image.Image:
    return Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).convert("RGB")


def _details(light: np.ndarray, radius: int) -> tuple[np.ndarray, np.ndarray]:
    """(slow part, details), both in log brightness: there a groove has the same depth in light and in shadow.
    Differences smaller than one brightness step of the file are noise."""
    log = np.log(light + .012)
    base = _smooth(log, radius, .06)
    d = _smooth(log, 2, .001) - base
    step = .8 / (255 * light + 4)
    return base, np.sign(d) * np.maximum(np.abs(d) - step, 0)


def _radius(shape: tuple[int, ...]) -> int:
    return max(4, max(shape[:2]) // 40)


# ---------- the enhanced pictures

def even_light(img: Image.Image) -> Image.Image:
    """Dark parts brightened, details stronger, colours kept."""
    rgb = _rgb(img)
    light = _light(rgb)
    base, d = _details(light, _radius(light.shape))
    low, high = np.percentile(base, [2, 98])
    target = np.log(.85) - (np.maximum(high, np.log(.5)) - base) * min(1.0, 1.0 / max(high - low, .4))
    out = np.exp(np.maximum(target, base) + 1.4 * d)
    gain = np.clip(out / (light + .012), .3, 12)[..., None]
    grey = np.clip((gain - 5) / 12, 0, .6)                # the colour of nearly black pixels is mostly noise
    return _image((rgb * (1 - grey) + light[..., None] * grey) * gain)


def detail_view(img: Image.Image) -> Image.Image:
    """Edges, grooves and textures alone, equally strong in light and shadow; brightness and colour are gone."""
    light = _light(_rgb(img))
    return _image(.5 + .2 * _levelled(light))


def _levelled(light: np.ndarray) -> np.ndarray:
    r = _radius(light.shape)
    _, d = _details(light, r)
    return d / (np.sqrt(np.maximum(_box(d * d, 2 * r), 0)) + .02)


def height_guess(img: Image.Image, light: str) -> Image.Image:
    """Heights that would give this shading with light from that side: bright = raised, dark = recessed. Only
    right where the surface has one colour: a painted line looks like a groove or a ridge to it."""
    lx, ly = LIGHTS[light]
    d = np.clip(_levelled(_light(_rgb(img))), -4, 4)
    h, w = d.shape
    pad = min(64, h - 1, w - 1)
    d = np.pad(d, pad, mode="reflect") if pad > 0 else d
    fy, fx = np.meshgrid(np.fft.fftfreq(d.shape[0]), np.fft.fftfreq(d.shape[1]), indexing="ij")
    slope = 2j * np.pi * (ly * fy - lx * fx)              # the rows of a picture run downwards
    size = (2 * np.pi) ** 2 * (fx ** 2 + fy ** 2)
    z = np.fft.ifft2(np.fft.fft2(d) * np.conj(slope) / (np.abs(slope) ** 2 + .06 * size + 1e-3)).real
    z = z[pad:pad + h, pad:pad + w] if pad > 0 else z
    z = z - _box(z, 3 * _radius((h, w)))
    return _image(.5 + z / max(4 * float(z.std()), 1e-9))


def find_light(path: str | Path, crop: list[float], shape: str) -> str | None:
    """The side the light comes from, seen from one shape known to be raised or recessed: a raised one is
    bright towards the light and dark away from it. None when the place has no such shading
    or lies half in a shadow."""
    if shape not in ("raised", "recessed"):
        raise ValueError('known = {"crop": [x0, y0, x1, y1], "shape": "raised" or "recessed"}')
    x0, y0, x1, y1 = crop
    more_x, more_y = .15 * (x1 - x0), .15 * (y1 - y0)
    img = _open(path)
    part = img.crop(_pixels(img.size, [max(0, x0 - more_x), max(0, y0 - more_y), min(1, x1 + more_x),
                                       min(1, y1 + more_y)]))
    log = np.log(_light(_rgb(_fit(part, 600))) + .012)
    d = _smooth(log, 2, .001) - np.median(log)
    edge = max(1, min(d.shape) // 20)
    around = [float(np.median(a)) for a in (d[:edge], d[-edge:], d[:, :edge], d[:, -edge:])]
    if max(around) - min(around) > .5:                    # the edge of a shadow runs through it
        return None
    d[np.abs(d) < .03] = 0
    v, u = np.meshgrid(np.linspace(-1, 1, d.shape[0]), np.linspace(-1, 1, d.shape[1]), indexing="ij")
    size = float(np.abs(d).sum())
    if size < .002 * d.size:
        return None
    side = 1 if shape == "raised" else -1
    x, y = side * float((d * u).sum()) / size, -side * float((d * v).sum()) / size
    if math.hypot(x, y) < .12:
        return None
    return max(LIGHTS, key=lambda n: (LIGHTS[n][0] * x + LIGHTS[n][1] * y) / math.hypot(*LIGHTS[n]))


# ---------- what the picture cannot show

def _windows(img: Image.Image) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    light = _light(_rgb(img)) * 255
    mean = _box(light, 4)
    return light, mean, np.sqrt(np.maximum(_box(light * light, 4) - mean ** 2, 0))


def unreliable(img: Image.Image) -> np.ndarray:
    """Pixels where a shape would not have left a trace: nearly black, burnt out, or dark and wiped flat by
    the file's compression."""
    light, mean, spread = _windows(img)
    bad = ((mean < 22) & (spread < 1.5)) | ((mean < 70) & (spread < .35)) | ((mean > 251) & (spread < .8))
    r = max(2, min(light.shape) // 150)
    return _box(bad.astype(float), r) > .6


def _problems(light: np.ndarray, bad: np.ndarray) -> list[str]:
    out = []
    if float(np.median(light)) < 62:
        out.append("dark")
    if float((light > 251).mean()) > .3:
        out.append("overexposed")
    fine, wide = _box(light, 1), _box(light, 4)
    step = np.abs(np.diff(light, axis=1))
    if min(light.shape) > 24 and float(np.percentile(np.abs(fine - wide), 99)) > 1.5:
        strong = step >= max(float(np.percentile(step, 98)), 1.0)
        near = np.abs(light[:, 5:] - light[:, :-5])[:, :strong.shape[1] - 4]
        part = strong[:, 2:2 + near.shape[1]]
        # how much of an edge's height is reached within one pixel: about half when sharp
        if part.any() and float(np.median(step[:, 2:2 + near.shape[1]][part] / (near[part] + 2))) < .3:
            out.append("blurred")
    if float(bad.mean()) > .3:
        out.append(f"{round(100 * float(bad.mean()))}% shows nothing")
    return out


# ---------- sheets

def _font(size: int) -> Any:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                                     # Pillow 10.0
        return ImageFont.load_default()


def _tag(draw: ImageDraw.ImageDraw, at: tuple[float, float], text: str, size: int = 18) -> None:
    font = _font(size)
    box = draw.textbbox(at, text, font=font)
    draw.rectangle((box[0] - 4, box[1] - 3, box[2] + 4, box[3] + 3), fill=(255, 255, 255))
    draw.text(at, text, fill=(0, 0, 0), font=font)


def _jpeg(img: Image.Image) -> bytes:
    data = io.BytesIO()
    img.save(data, "JPEG", quality=90, subsampling=0)
    return data.getvalue()


def plain(path: str | Path, max_side: int = OVERVIEW) -> bytes:
    return _jpeg(_image(_rgb(_fit(_open(path), max_side))))


def _tiles(size: tuple[int, int]) -> dict[str, list[float]]:
    """Lettered rows, numbered columns, each tile a little larger than its cell, so nothing lies on a cut."""
    w, h = size
    cols = max(1, min(5, round(4 * math.sqrt(w / h * .75))))
    rows = max(1, min(5, round(cols * h / w)))
    more = .12
    return {f"{'ABCDE'[r]}{c + 1}": [round(max(0, (c - more) / cols), 3), round(max(0, (r - more) / rows), 3),
                                     round(min(1, (c + 1 + more) / cols), 3), round(min(1, (r + 1 + more) / rows), 3)]
            for r in range(rows) for c in range(cols)}


def tile_box(name: str, tiles: dict[str, Any]) -> list[float]:
    tile = tiles.get(name.strip().upper())
    if tile is None:
        raise ValueError(f"no tile {name!r}; tiles: {', '.join(tiles)}")
    return list(tile["crop"] if isinstance(tile, dict) else tile)


def box_of(path: str | Path, tile: str) -> list[float]:
    return tile_box(tile, _tiles(_open(path).size))


def _pixels(size: tuple[int, int], crop: list[float]) -> tuple[int, int, int, int]:
    w, h = size
    x0, y0 = min(w - 1, int(crop[0] * w)), min(h - 1, int(crop[1] * h))
    return x0, y0, max(x0 + 1, round(crop[2] * w)), max(y0 + 1, round(crop[3] * h))


def overview(path: str | Path) -> tuple[dict[str, Any], bytes]:
    """(report, picture with the tiles drawn on it). look_closer: tiles with the most detail first."""
    img = _open(path)
    full = img.size
    work = _image(_rgb(_fit(img, 2000)))
    light, bad, detail = _light(_rgb(work)) * 255, unreliable(work), np.abs(_levelled(_light(_rgb(work))))
    tiles: dict[str, Any] = {}
    amount = {}
    for name, crop in _tiles(full).items():
        x0, y0, x1, y1 = _pixels(work.size, crop)
        cut = (slice(y0, y1), slice(x0, x1))
        tiles[name] = {"crop": crop, "problems": _problems(light[cut], bad[cut])}
        amount[name] = float((detail[cut] > .8).mean())
    most = max(amount.values())
    report: dict[str, Any] = {"pixels": list(full), "tiles": tiles, "look_closer": [
        n for n in sorted(amount, key=lambda n: -amount[n]) if amount[n] > .35 * most and most > .01][:8]}
    if sum(bool(t["problems"]) for t in tiles.values()) * 2 >= len(tiles):
        report["better_picture"] = ASK
    show = work.copy()
    show.thumbnail((OVERVIEW, OVERVIEW))
    if max(show.size) < 900:
        k = min(MAX_ENLARGE, 900 / max(show.size))
        show = show.resize((max(1, round(show.width * k)), max(1, round(show.height * k))), Image.Resampling.BICUBIC)
    draw = ImageDraw.Draw(show)
    cols = max(int(n[1:]) for n in tiles)
    rows = len(tiles) // cols
    for i in range(1, max(cols, rows)):
        for n, line in ((cols, (show.width * i / cols, 0, show.width * i / cols, show.height)),
                        (rows, (0, show.height * i / rows, show.width, show.height * i / rows))):
            if i < n:
                draw.line(line, fill=(255, 255, 255), width=1)
    for name in tiles:
        _tag(draw, ((int(name[1:]) - 1) * show.width / cols + 6, "ABCDE".index(name[0]) * show.height / rows + 6), name)
    return report, _jpeg(show)


def _hatch(img: Image.Image, mask: np.ndarray) -> None:
    """Thin slanted lines over places that show nothing."""
    m = np.asarray(Image.fromarray(mask).resize(img.size))
    y, x = np.nonzero(m)
    on = (x + y) % 14 < 2
    a = np.array(img)
    a[y[on], x[on]] = (205, 70, 160)
    img.paste(Image.fromarray(a))


def _layout(w: int, h: int, count: int) -> tuple[int, float]:
    """Columns and scale that show the panels largest within what Claude sees."""
    best = (1, 0.0)
    for cols in range(1, count + 1):
        rows = -(-count // cols)
        room = min((MAX_EDGE - 8 * cols) / (cols * w), (MAX_EDGE - 36 * rows) / (rows * h), MAX_ENLARGE)
        room = min(room, math.sqrt(MAX_PATCHES * 28 ** 2 / (cols * w * rows * h)) * .97)
        if room > best[1]:
            best = (cols, room)
    return best


def close_up(path: str | Path, crop: list[float], light: str | None = None) -> tuple[dict[str, Any], bytes]:
    """(report, sheet): one part of the picture, from the original pixels, side by side in up to four views."""
    img = _open(path)
    part = _image(_rgb(img.crop(_pixels(img.size, crop))))
    names = ["picture", "brightened", "detail", *(["height guess"] if light else [])]
    cols, scale = _layout(*part.size, len(names))
    size = (max(1, int(part.width * scale)), max(1, int(part.height * scale)))
    mask = unreliable(part)
    if max(part.size) > 2400:
        part = _fit(part, 2400)
    big = part.resize(size, Image.Resampling.BICUBIC if scale > 1 else Image.Resampling.LANCZOS)
    source = big if scale > 1 else part                   # enlarged first: smoother; shrunk last: sharper
    panels = [big, even_light(source), detail_view(source), *([height_guess(source, light)] if light else [])]
    rows = -(-len(names) // cols)
    bar = 28
    sheet = Image.new("RGB", (cols * size[0] + 8 * (cols - 1), rows * (size[1] + bar)), "white")
    draw = ImageDraw.Draw(sheet)
    for i, (name, panel) in enumerate(zip(names, panels, strict=True)):
        panel = panel.resize(size, Image.Resampling.LANCZOS) if panel.size != size else panel
        if i:
            _hatch(panel, mask)
        x, y = (i % cols) * (size[0] + 8), (i // cols) * (size[1] + bar)
        sheet.paste(panel, (x, y + bar))
        text = f"height guess, light {light}: bright = raised" if name == "height guess" else name
        draw.text((x + 4, y + 3), text, fill=(0, 0, 0), font=_font(18))
    report: dict[str, Any] = {"crop": crop, "panels": names, "enlarged": round(scale, 1),
                              "problems": _problems(_light(_rgb(part)) * 255, mask)}
    if mask.any():
        report["hatched"] = f"{max(1, round(100 * float(mask.mean())))}% shows nothing: read no shapes there"
    return report, _jpeg(sheet)


def pair(picture: str | Path, crop: list[float] | None, shot_png: bytes, label: str) -> bytes:
    """The picture next to the model; for a crop also the detail view of both below."""
    height = 760 if crop else 640
    img = _open(picture)
    left = _image(_rgb(img.crop(_pixels(img.size, crop)) if crop else _fit(img, 2000)))
    right = Image.open(io.BytesIO(shot_png)).convert("RGB")
    wide = left.width / left.height + right.width / right.height
    height = min(height, int((MAX_EDGE - 12) / wide))
    if crop:                                              # two rows: both must fit in what Claude sees
        height = min(height, int(math.sqrt(MAX_PATCHES * 28 ** 2 / (2 * wide))))
    both = [p.resize((max(1, round(p.width * height / p.height)), height), Image.Resampling.LANCZOS)
            for p in (left, right)]
    rows = [(both, ("Picture (crop)" if crop else "Picture", label))]
    if crop:
        mask = unreliable(left)
        views = [detail_view(p) for p in both]
        _hatch(views[0], mask)
        rows.append((views, ("Picture, detail view", f"{label}, detail view")))
    bar = 28
    out = Image.new("RGB", (both[0].width + 12 + both[1].width, len(rows) * (height + bar)), "white")
    draw = ImageDraw.Draw(out)
    for i, (pictures, texts) in enumerate(rows):
        for x, picture_, text in zip((0, both[0].width + 12), pictures, texts, strict=True):
            out.paste(picture_, (x, i * (height + bar) + bar))
            draw.text((x + 4, i * (height + bar) + 3), text, fill=(0, 0, 0), font=_font(18))
    return _jpeg(out)


# ---------- the feature list

def _file(path: str | Path) -> Path:
    digest = hashlib.sha256(Path(path).expanduser().read_bytes()).hexdigest()[:24]
    return platforms.bridge_dir() / "pictures" / f"{digest}.json"


def load_features(path: str | Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(_file(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [f for f in data if isinstance(f, dict) and f.get("name")] if isinstance(data, list) else []


def check_crop(crop: Any) -> list[float]:
    try:
        box = [float(c) for c in crop]
    except (TypeError, ValueError):
        box = []
    if len(box) != 4 or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
        raise ValueError("crop = [x0, y0, x1, y1] as fractions 0..1 of the picture, left to right, top to bottom")
    return box


def _feature(raw: Any, old: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(raw, dict) or not str(raw.get("name") or "").strip():
        raise ValueError('a feature is {"name", "crop", "shape", "depth_mm", "evidence", "note", "built"}')
    new = {**(old or {"shape": "unclear", "evidence": [], "built": False}),
           **{k: raw[k] for k in ("crop", "shape", "depth_mm", "evidence", "note", "built") if raw.get(k) is not None}}
    new["name"] = old["name"] if old else str(raw["name"]).strip()
    if new["shape"] not in SHAPES:
        raise ValueError(f"{new['name']}: shape is one of {', '.join(SHAPES)}")
    if new.get("crop") is not None:
        new["crop"] = check_crop(new["crop"])
    if isinstance(new["evidence"], str):
        new["evidence"] = [e.strip() for e in new["evidence"].split(",") if e.strip()]
    unknown = [str(e) for e in new["evidence"] if e not in EVIDENCE]
    if unknown:
        raise ValueError(f"{new['name']}: evidence {', '.join(unknown)} unknown; use {', '.join(EVIDENCE)}, "
                         "and note for anything else")
    new["built"] = bool(new["built"])
    return new


def _doubt(f: dict[str, Any], mask: np.ndarray) -> str:
    """Why a feature is not read safely yet; "" when it is."""
    if f.get("crop") and "second picture" not in f["evidence"]:
        x0, y0, x1, y1 = _pixels((mask.shape[1], mask.shape[0]), f["crop"])
        if float(mask[y0:y1, x0:x1].mean()) > .6:
            return f"{f['name']}: this picture shows too little there; use another one or ask the user for one"
    if f["shape"] == "unclear":
        return (f"{f['name']}: raised or recessed? Open it with light=<side the light comes from>, compare a second "
                "picture, or ask the user")
    kinds = {"shading" if e == "height guess" else e for e in f["evidence"]}
    if f["shape"] in ("raised", "recessed") and len(kinds) < 2:
        return (f"{f['name']}: {f['shape']} rests on {' and '.join(kinds) or 'nothing'} alone; find a second kind of "
                "evidence (highlight edge, cast shadow, occlusion, outline, second picture, known object)")
    return ""


def save_features(path: str | Path, features: list[Any]) -> dict[str, Any]:
    """Adds features or changes those with the same name."""
    found = {str(f["name"]).lower(): f for f in load_features(path)}
    for raw in features:
        key = str(raw.get("name") or "").strip().lower() if isinstance(raw, dict) else ""
        found[key] = _feature(raw, found.get(key))
    everything = list(found.values())
    file = _file(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    fresh = file.with_suffix(f".{os.getpid()}.tmp")
    fresh.write_text(json.dumps(everything, ensure_ascii=False), encoding="utf-8")
    fresh.replace(file)
    for old in sorted(file.parent.glob("*.json"), key=os.path.getmtime, reverse=True)[KEEP:]:
        old.unlink(missing_ok=True)
    mask = unreliable(_image(_rgb(_fit(_open(path), 2000))))
    return {"features": everything, "open": [f["name"] for f in everything if not f["built"]],
            "check_again": [d for d in (_doubt(f, mask) for f in everything) if d]}


def features_in(path: str | Path, crop: list[float] | None) -> list[dict[str, Any]]:
    """The features whose middle lies in the crop; all without one."""
    def inside(f: dict[str, Any]) -> bool:
        if crop is None or not f.get("crop"):
            return crop is None
        x, y = (f["crop"][0] + f["crop"][2]) / 2, (f["crop"][1] + f["crop"][3]) / 2
        return crop[0] <= x <= crop[2] and crop[1] <= y <= crop[3]
    return [f for f in load_features(path) if inside(f)]
