"""Test photos of a plate with known raised and recessed features, in good and in bad light."""

from __future__ import annotations

import io
from typing import Any

import numpy as np
from PIL import Image

LIGHTS = {"top-left": (-.5, .6), "top": (0., .78), "top-right": (.5, .6), "left": (-.78, 0.), "right": (.78, 0.),
          "bottom-left": (-.5, -.6), "bottom": (0., -.78), "bottom-right": (.5, -.6)}
KINDS = ("disc", "panel", "slot")
MODES = ("good", "shadow", "dark", "blurred", "jpeg")
SIZE = (1200, 900)


def plate(seed: int = 3, mode: str = "good", light: str = "top-left", empty: tuple[int, ...] = (),
          height: float = 6.0, size: tuple[int, int] = SIZE) -> tuple[Image.Image, list[dict[str, Any]]]:
    """4 x 3 features; the truth names each one's kind, box (fractions of the picture) and side."""
    rng = np.random.default_rng(seed)
    w, h = size
    y, x = np.mgrid[0:h, 0:w].astype(float)
    k = w / 1200
    z = np.zeros((h, w))
    truth = []
    for i in range(12):
        cx, cy = (150 + 300 * (i % 4)) * k, (150 + 300 * (i // 4)) * k
        side, kind = int(rng.choice([-1, 1])), KINDS[int(rng.integers(3))]
        if i in empty:
            truth.append({"cell": i, "kind": "none", "side": 0, "box": None})
            continue
        if kind == "disc":
            d, hw, hh = np.hypot(x - cx, y - cy) - 60 * k, 60, 60
        else:
            hw, hh = (80, 40) if kind == "panel" else (90, 9)
            d = np.maximum(abs(x - cx) - hw * k, abs(y - cy) - hh * k)
        z += side * height * k / (1 + np.exp(np.clip(d / (3 * k), -40, 40)))
        box = [(cx - (hw + 12) * k) / w, (cy - (hh + 12) * k) / h, (cx + (hw + 12) * k) / w, (cy + (hh + 12) * k) / h]
        truth.append({"cell": i, "kind": kind, "side": side, "box": [round(float(b), 4) for b in box]})
    gy, gx = np.gradient(z)
    n = np.dstack((-gx, gy, np.ones_like(z)))                       # y up, as the light is given
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    lx, ly = LIGHTS[light]
    shade = np.clip(n @ np.array([lx, ly, .62]) / np.linalg.norm([lx, ly, .62]), 0, 1)
    lamp = np.full((h, w), .9)
    if mode == "shadow":
        lamp[x + .4 * y > 800 * k] = .07
    elif mode == "dark":
        lamp[:] = .035
    img = .75 * shade * lamp + .004 + rng.normal(0, .002, (h, w))
    out = Image.fromarray((np.clip(img, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)).convert("RGB")
    if mode == "blurred":
        out = out.resize((w // 9, h // 9), Image.Resampling.BOX).resize((w, h), Image.Resampling.BICUBIC)
    elif mode == "jpeg":
        dark = Image.fromarray((np.clip(img * .06, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)).convert("RGB")
        data = io.BytesIO()
        dark.save(data, "JPEG", quality=25)
        out = Image.open(data).convert("RGB")
    return out, truth
