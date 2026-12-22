"""make_part's catalog: defaults, and wrong requests refused with a reason before any geometry."""

import numpy as np
import pytest

from freecad_bridge.parts import car_shape, catalog, surface_math


def LINE(y):  # noqa: N802
    return {"points": [[0, y, 1], [3, y, 2], [6, y, 2], [9, y, 1]]}


def test_defaults_are_filled_in_and_values_converted():
    p = catalog.resolve("gear", {"teeth": "24", "module": 2})
    assert p["teeth"] == 24 and isinstance(p["teeth"], int) and p["module"] == 2.0 and p["pressure_deg"] == 20.0


@pytest.mark.parametrize(("family", "params", "says"), [
    ("unicorn", {}, "available"),
    ("gear", {"tooth": 20}, "tooth"),
    ("gear", {"teeth": 4}, "8 teeth"),
    ("gear", {"teeth": 10, "bore": 9}, "root circle"),
    ("gear", {"module": -1}, "negative"),
    ("gear", {"teeth": "many"}, "int"),
    ("bolt", {"size": "M7"}, "M8"),
    ("spring", {"wire": 5, "free_length": 20}, "solid"),
    ("spring", {"wire": 12, "free_length": 200}, "too thick"),
    ("hinge", {"knuckles": 4}, "odd"),
    ("enclosure", {"lid": 30}, "lower"),
    ("snap_box", {"material": "gold"}, "PETG"),
    ("knob", {"diameter": 8}, "wall"),
    ("faired_body", {"lines": []}, "at least 3 lines"),
    ("faired_body", {"lines": [LINE(0), LINE(1)]}, "at least 3 lines"),
    ("faired_body", {"lines": [LINE(1), LINE(2), LINE(0)]}, "first line"),
    ("faired_body", {"lines": [LINE(0), LINE(2), LINE(1)]}, "last line"),
    ("faired_body", {"lines": [LINE(0), {"points": [[0, 1, 1], [1, 1, 1]]}, LINE(0)]}, "4 points"),
    ("faired_body", {"lines": [LINE(0), {"points": [[0, 1, 1], [2, 1, 1], [1, 1, 1], [9, 1, 1]]}, LINE(0)]}, "rear"),
    ("faired_body", {"lines": [LINE(0), {"points": [[3, 1, 1], [4, 1, 1], [5, 1, 1], [9, 1, 1]]}, LINE(0)]}, "start"),
    ("faired_body", {"lines": [LINE(0), {"points": [[0, 1, 1], [1, 1], [5, 1, 1], [9, 1, 1]]}, LINE(0)]}, "x, y, z"),
    ("faired_body", {"lines": [LINE(0), LINE(-1), LINE(0)]}, "negative y"),
    ("faired_body", {"lines": [LINE(0), LINE(1), LINE(0)], "poles": 3}, "poles"),
])
def test_impossible_requests_say_why(family, params, says):
    with pytest.raises(ValueError, match=says):
        catalog.resolve(family, params)


def test_every_family_has_a_description_and_valid_defaults():
    for name, info in catalog.describe().items():
        assert info["what"] and info["params"]
        catalog.resolve(name)


def test_faired_body_keeps_its_lines():
    lines = [LINE(0), {**LINE(5), "crease": True}, LINE(0)]
    p = catalog.resolve("faired_body", {"lines": lines, "name": "Lower"})
    assert p["lines"] == lines and p["poles"] == 13 and p["name"] == "Lower"


def test_a_thread_family_covers_bottle_necks_and_caps():
    p = catalog.resolve("thread", {"major": 32, "pitch": 3, "length": 4.5})
    assert p["kind"] == "external" and p["clearance"] == 0.3 and p["major"] == 32.0
    assert "thread" in catalog.describe() and "neck" in catalog.describe()["thread"]["what"]
    with pytest.raises(ValueError, match="kind"):
        catalog.resolve("thread", {"kind": "sideways"})
    with pytest.raises(ValueError, match="pitch"):
        catalog.resolve("thread", {"major": 6, "pitch": 3})


def test_car_detail_families_have_sensible_defaults_and_refuse_nonsense():
    wheel = catalog.resolve("wheel", {"diameter": 60, "spokes": 5})
    assert wheel["width"] < wheel["diameter"] and wheel["rim"] < wheel["diameter"] and wheel["bore"] > 0
    lamp = catalog.resolve("lamp", {"width": 30})
    assert lamp["shape"] == "rect" and lamp["depth"] > 0
    pattern = catalog.resolve("pattern", {"cells": "honeycomb", "cell": 4})
    assert pattern["bar"] < pattern["cell"] and pattern["kind"] == "panel"
    for family, params, says in (("wheel", {"rim": 70, "diameter": 60}, "rim"),
                                 ("wheel", {"spokes": 1}, "spokes"),
                                 ("lamp", {"shape": "star"}, "shape"),
                                 ("pattern", {"cells": "paisley"}, "cells"),
                                 ("pattern", {"bar": 5, "cell": 4}, "bar")):
        with pytest.raises(ValueError, match=says):
            catalog.resolve(family, params)


def test_toy_families_have_tested_defaults_and_refuse_nonsense():
    plate = catalog.resolve("stud_plate", {"studs_x": 12, "studs_y": 12})
    assert plate["pitch"] == 16.0 and plate["stud_d"] == 9.35 and plate["stud_h"] == 4.4
    with pytest.raises(ValueError, match="1 to 32"):
        catalog.resolve("stud_plate", {"studs_x": 0})
    with pytest.raises(ValueError, match="wall"):
        catalog.resolve("stud_plate", {"hollow": 9.0})
    key = catalog.resolve("tile_connector", {})
    assert key["gap"] == 0.2 and key["coupon"] is False
    with pytest.raises(ValueError, match="waist"):
        catalog.resolve("tile_connector", {"waist": 17.0})
    with pytest.raises(ValueError, match="gap"):
        catalog.resolve("tile_connector", {"gap": 1.0})


@pytest.mark.parametrize("params,says", [
    ({"style": "truck"}, "sports, sedan, suv"), ({"length": 40}, "60 mm"), ({"color": "red"}, "#c8102e"),
    ({"spokes": 2}, "spokes"), ({"width": 200}, "not shaped like a car"), ({"wheel_d": 40}, "do not fit")])
def test_a_car_that_cannot_work_is_refused_with_the_reason(params, says):
    with pytest.raises(ValueError, match=says):
        catalog.resolve("car", params)


@pytest.mark.parametrize("style", ["sports", "sedan", "suv"])
def test_the_roof_of_a_car_does_not_sag_along_the_middle(style):
    p = catalog.resolve("car", {"style": style})
    top = surface_math.patches(car_shape.lines(p)["cabin"], 9)[0]
    z = surface_math.evaluate_surface(top, np.linspace(0.05, 0.95, 30), np.linspace(0, 1, 40))[:, :, 2]
    assert (z.max(axis=1) - z[:, 0]).max() < 0.05
