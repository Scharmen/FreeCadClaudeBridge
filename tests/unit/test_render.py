"""The bridge's own pictures of a model: what is in front, light, recesses, colours, no FreeCAD needed."""

import io

import numpy as np
import pytest
from PIL import Image

from freecad_bridge import imaging, render

QUADS = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


def box(tmp_path, name, low, high, color, transparency=0.0):
    (x0, y0, z0), (x1, y1, z1) = low, high
    pts = np.array([(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                    (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], float)
    verts = np.concatenate([pts[list(q)] for q in QUADS])
    tris = np.concatenate([[(4 * i, 4 * i + 1, 4 * i + 2), (4 * i, 4 * i + 2, 4 * i + 3)] for i in range(6)])
    base = str(tmp_path / name)
    verts.astype("<f8").tofile(base + ".pts")
    tris.astype("<i4").tofile(base + ".tris")
    return {"base": base, "sizes": [2] * 6, "colors": [color] * 6, "transparency": transparency}


def pixels(shot):
    return np.asarray(Image.open(io.BytesIO(shot["png"])).convert("RGB")).astype(float)


def test_the_nearer_part_hides_the_one_behind_it(tmp_path):
    scene = render.load([box(tmp_path, "a", (0, 0, 0), (10, 10, 10), (1, 0, 0)),
                         box(tmp_path, "b", (0, -20, 0), (10, -15, 10), (0, 0, 1))])
    front, rear = (pixels(render.draw(scene, v))[180, 240] for v in ("Front", "Rear"))
    assert front[2] > 2 * front[0] and rear[0] > 2 * rear[2]


def test_a_dark_part_in_a_dark_recess_can_be_told_from_its_frame(tmp_path):
    black = (.1, .1, .1)
    items = [box(tmp_path, "back", (0, 5, 0), (40, 8, 30), black)]
    items += [box(tmp_path, f"bar{i}", (x, 0, 0), (x + 4, 5, 30), black) for i, x in enumerate((0, 12, 24, 36))]
    row = pixels(render.draw(render.load(items), "Front"))[180].mean(axis=1)
    inside = row[row < 250]
    assert inside.max() - inside.min() > 30


def test_glass_lets_the_colour_behind_it_through(tmp_path):
    red = box(tmp_path, "a", (0, 0, 0), (10, 10, 10), (1, 0, 0))
    pane = box(tmp_path, "b", (0, -3, 0), (10, -2, 10), (0, 0, 1), .7)
    seen = pixels(render.draw(render.load([red, pane]), "Front"))[180, 240]
    assert seen[0] > seen[2] > 60


def test_a_part_throws_a_shadow_on_the_one_below(tmp_path):
    plate = box(tmp_path, "a", (-30, -30, 0), (30, 30, 1), (.8, .8, .8))
    alone = pixels(render.draw(render.load([plate]), "Top"))
    roof = box(tmp_path, "b", (-5, -5, 20), (5, 5, 22), (.8, .8, .8))
    under = pixels(render.draw(render.load([plate, roof]), "Top"))
    assert ((alone.mean(axis=2) - under.mean(axis=2)) > 40).sum() > 200


@pytest.mark.parametrize("view", list(render.VIEWS))
def test_the_camera_text_gives_the_sheet_its_axes_and_scale(tmp_path, view):
    scene = render.load([box(tmp_path, "a", (0, 0, 0), (30, 20, 10), (.5, .5, .5))])
    cam = imaging.parse_camera(render.draw(scene, view, (200, 150))["camera"])
    right, top, _back = render._frame(*render.VIEWS[view])
    assert np.allclose(cam["right"], right, atol=1e-6) and np.allclose(cam["up"], top, atol=1e-6)
    assert cam["height"] > 9


def test_an_empty_scene_says_so():
    with pytest.raises(ValueError, match="nothing"):
        render.load([])


def test_size_and_centre_come_from_what_is_drawn(tmp_path):
    scene = render.load([box(tmp_path, "a", (0, 0, 0), (30, 20, 10), (.5, .5, .5))])
    assert render.extent(scene) == [30, 20, 10, 15, 10, 5]
