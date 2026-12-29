"""Letters against the line a printer lays: 0.4 mm wide strokes are lost in a first layer of 0.5 mm lines."""

import math

import pytest

from claudebridge.printkit import strokes

BOX = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6),
       (3, 0, 4), (3, 4, 7)]


def bar(width, length=10.0, z=0.0, height=0.6, angle=0.0, at=(0.0, 0.0)):
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    flat = [(0, 0), (length, 0), (length, width), (0, width)]
    turned = [(at[0] + x * c - y * s, at[1] + x * s + y * c) for x, y in flat]
    return [(x, y, z) for x, y in turned] + [(x, y, z + height) for x, y in turned], BOX


def join(*bodies):
    verts, tris = [], []
    for v, t in bodies:
        tris += [tuple(i + len(verts) for i in tri) for tri in t]
        verts += v
    return verts, tris


@pytest.mark.parametrize("nozzle, widths", [(0.2, (0.25, 0.22)), (0.4, (0.5, 0.42)), (0.6, (0.7, 0.62)),
                                            (0.8, (0.9, 0.82))])
def test_lines_are_wider_than_the_nozzle(nozzle, widths):
    assert strokes.line_widths(nozzle) == widths
    assert 2 * widths[0] - 1e-9 <= strokes.safe_width(nozzle) <= 2 * widths[0] + 0.11


@pytest.mark.parametrize("angle", [0, 17, 45, 90, 133])
def test_a_letter_as_wide_as_the_nozzle_is_too_narrow_on_the_bed(angle):
    got = strokes.narrowest(*bar(0.4, angle=angle), 0.4)
    assert got and got["mm"] == pytest.approx(0.4, abs=0.01) and got["line"] == 0.5 and got["first"]
    assert got["lost"] and got["safe"] == 1.0


def test_above_the_bed_the_line_is_narrower():
    assert strokes.narrowest(*bar(0.45, z=5.0), 0.4) is None
    assert strokes.narrowest(*bar(0.45), 0.4)["first"]
    got = strokes.narrowest(*bar(0.4, z=5.0), 0.4)
    assert got and got["line"] == 0.42 and not got["first"]


def test_what_is_wide_enough_is_fine():
    assert strokes.narrowest(*bar(1.0), 0.4) is None
    assert strokes.narrowest(*bar(0.8, z=5.0), 0.4) is None, "a plain thin wall above the bed is no finding"
    assert strokes.narrowest(*bar(20.0, 30.0, height=10.0), 0.4) is None


@pytest.mark.parametrize("width", [0.7, 0.8, 0.95])
def test_a_letter_with_room_for_one_line_but_not_two_shows_gaps_on_the_bed(width):
    got = strokes.narrowest(*bar(width), 0.4)
    assert got and got["mm"] == pytest.approx(width, abs=0.01) and got["first"] and not got["lost"]


def test_lost_strokes_are_named_before_strokes_with_gaps():
    got = strokes.narrowest(*join(*[bar(0.8, at=(0.0, 3.0 * i)) for i in range(6)], bar(0.4, at=(0.0, 30.0))), 0.4)
    assert got and got["lost"] and got["mm"] == pytest.approx(0.4, abs=0.01)


def test_a_finding_higher_up_does_not_hide_the_first_layer():
    got = strokes.narrowest(*join(bar(0.8), bar(0.3, z=5.0)), 0.4)
    assert got and not got["first"] and got["on_bed"]


def test_the_tip_of_a_wedge_is_not_a_stroke():
    flat = [(0, 0), (10, 0), (0, 6)]
    verts = [(x, y, z) for z in (0, 2) for x, y in flat]
    tris = [(0, 2, 1), (3, 4, 5), (0, 1, 4), (0, 4, 3), (1, 2, 5), (1, 5, 4), (2, 0, 3), (2, 3, 5)]
    assert strokes.narrowest(verts, tris, 0.4) is None


def test_many_small_tips_are_no_stroke_either():
    assert strokes.narrowest(*join(*[bar(0.3, length=1.0, at=(3.0 * i, 0.0)) for i in range(20)]), 0.4) is None


def test_the_gap_between_two_letters_is_not_a_stroke():
    assert strokes.narrowest(*join(bar(2.0), bar(2.0, at=(0.0, 2.3))), 0.4) is None


def test_flat_lettering_on_a_tall_model_is_seen():
    body, letter = bar(20.0, 30.0, height=40.0), bar(0.3, z=40.0, at=(5.0, 5.0))
    got = strokes.narrowest(*join(body, letter), 0.4)
    assert got and got["mm"] == pytest.approx(0.3, abs=0.01) and 40 < got["z"] < 40.6


def test_nothing_is_no_stroke():
    assert strokes.narrowest([], [], 0.4) is None
