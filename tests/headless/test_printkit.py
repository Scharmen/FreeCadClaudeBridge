# ruff: noqa: E501
"""The print export against a real FreeCAD: a small car with coloured parts, wheels and an axle.

Set FREECAD_TARGET (see test_real_freecad.py).
"""

import json
import os
import zipfile
from pathlib import Path

import pytest
from design import score

from freecad_bridge import installer

TARGET = os.environ.get("FREECAD_TARGET")
pytestmark = pytest.mark.skipif(not TARGET, reason="FREECAD_TARGET not set")
ADDON = Path(__file__).resolve().parents[2] / "plugin/addon/ClaudeBridge"

MODEL = """
import FreeCAD as App, Part, json
V = App.Vector
d = App.newDocument("Car")
def add(name, shape):
    o = d.addObject("Part::Feature", name)
    o.Shape = shape
    return o
add("Body", Part.makeBox(100, 40, 25, V(0, -20, 10)))
add("Roof", Part.makeBox(50, 30, 15, V(25, -15, 35)))
add("Lamp", Part.makeBox(6, 8, 6, V(-6, -14, 22)))
add("Stripe", Part.makeBox(90, 40, 0.3, V(5, -20, 35)))
for name, x, y0 in (("FL", 20, 20.5), ("RL", 80, 20.5), ("FR", 20, -30.5), ("RR", 80, -30.5)):
    y = V(0, 1, 0)
    add("Tyre_" + name, Part.makeCylinder(12, 10, V(x, y0, 12), y).cut(Part.makeCylinder(8, 10, V(x, y0, 12), y)))
    add("Rim_" + name, Part.makeCylinder(8, 10, V(x, y0, 12), y))
d.recompute()
d.saveAs(WORK + "/car.FCStd")
App.closeDocument(d.Name)
COLORS = {"Body": "#0a5a2b", "Roof": "#000000", "Lamp": "#b4b6ba", "Stripe": "#c8141a"}
for n in ("FL", "RL", "FR", "RR"):
    COLORS["Tyre_" + n] = "#141416"
    COLORS["Rim_" + n] = "#b4b6ba"
MOVING = [{"objects": ["Tyre_" + n, "Rim_" + n], "axis": "y", "axle": None} for n in ("FL", "RL", "FR", "RR")]
"""


@pytest.fixture(scope="module")
def cmd():
    found = installer.discover(TARGET)
    assert found, f"no FreeCAD found at {TARGET}"
    return found[0].command


MONO = {"name": "Mono", "bed": [250, 250, 250], "nozzle": 0.4, "slots": 1, "process": "fdm"}


def run(cmd, tmp, join="pins", printer=None, moving=True, extra="", lang="de", plan_only=False, merge=False):
    printer = printer or {"name": "Test", "bed": [250, 250, 250], "nozzle": 0.4, "slots": 4, "process": "fdm"}
    code = (f"import sys\nsys.path.insert(0, {str(ADDON)!r})\nWORK = {str(tmp)!r}\n" + MODEL + extra
            + "from claudebridge.printkit import engine\n"
            + f"_result = engine.run(WORK + '/car.FCStd', {{'colors': COLORS, 'printer': {printer!r}, 'join': {join!r}, "
            + f"'whole': True, 'split': True, 'moving': MOVING if {moving} else [], 'lang': {lang!r}, 'name': 'Car', "
            + f"'plan_only': {plan_only}, 'merge_colors': {merge}}}, "
            + "WORK + '/kit')\n")
    return score.run_freecad(code, cmd)


@pytest.fixture(scope="module")
def pins(cmd, tmp_path_factory):
    """Four colour slots: everything fixed is one print."""
    tmp = tmp_path_factory.mktemp("pins")
    return tmp, run(cmd, tmp)


@pytest.fixture(scope="module")
def mono(cmd, tmp_path_factory):
    """One colour at a time: every colour is a part of its own, so the joints show."""
    tmp = tmp_path_factory.mktemp("mono")
    return tmp, run(cmd, tmp, printer=MONO)


def _volumes(cmd, tmp, r):
    code = (f"import Part, json\nr = json.loads({json.dumps(json.dumps(r['pieces']))})\nout = {{}}\nshapes = {{}}\n"
            f"for p in r:\n    s = Part.read({str(tmp / 'kit')!r} + '/' + p['brep'])\n    shapes[p['objects'][0]] = s\n"
            "    out[p['objects'][0]] = (round(s.Volume, 2), s.isValid())\n"
            "out['_clash'] = max([round(a.common(b).Volume, 3) for i, a in enumerate(shapes.values()) "
            "for b in list(shapes.values())[i + 1:]] or [0])\n_result = out\n")
    return score.run_freecad(code, cmd)


def test_the_whole_model_is_one_coloured_print(pins):
    tmp, r = pins
    path = tmp / "kit" / r["whole"]["file"]
    assert path.is_file() and r["whole"]["fits"] is True and r["whole"]["colors"] == 4
    assert zipfile.ZipFile(path).testzip() is None
    assert {"#0a5a2b", "#c8141a"} <= set(r["whole"]["palette"])


def test_with_one_colour_at_a_time_every_colour_has_its_own_plate_and_closed_parts(mono):
    tmp, r = mono
    colors = {p["color_name"] for p in r["plates"]}
    assert {"Gruen", "Schwarz", "Silber"} <= colors
    for plate in r["plates"]:
        assert (tmp / "kit" / plate["file"]).is_file()
    for piece in r["pieces"]:
        assert piece["closed"] is True, piece
        assert (tmp / "kit" / piece["stl"]).is_file()


def test_a_part_too_thin_for_a_print_of_its_own_goes_into_its_neighbour_and_is_named_for_painting(mono):
    _tmp, r = mono
    assert "Stripe" in r["painted"]
    assert not any("Stripe" in p["objects"] for p in r["pieces"] if p["color_name"] == "Rot")


def test_colours_that_run_up_the_model_are_parts_and_flat_ones_are_printed_in(pins):
    _tmp, r = pins
    fixed = [p for p in r["prints"] if not p["moving"]]
    main = next(p for p in fixed if "Body" in p["objects"])
    assert "Stripe" in main["objects"] and "Roof" in main["objects"], "flat, and stacked in height"
    assert "Lamp" not in main["objects"], "the lamp would change colour on 30 layers"
    assert main["changes"] <= 12 and r["painted"] == [] and main["support"] is False
    wheels = [p for p in r["prints"] if p["moving"]]
    assert len(wheels) == 8 and all(len(p["colors"]) == 1 for p in wheels), "tyre and rim are printed apart"


def test_nothing_in_the_kit_is_glued(pins, mono):
    for _tmp, r in (pins, mono):
        assert not r["kit"]["glue"] and not r["kit"]["joints"].get("glue") and not r["kit"]["joints"].get("loose"), r["joints"]
        assert all(m["hub"] for m in r["moving"])


def test_every_plate_has_one_main_colour_and_the_kit_costs_few_changes(pins):
    _tmp, r = pins
    main = {p["id"]: p["colors"][0] for p in r["prints"]}
    for plate in r["plates"]:
        assert len({main[i] for i in plate["prints"]}) == 1, plate
    assert r["cost"]["changes"] <= 12 < 60 < r["whole"]["cost"]["changes"], (r["cost"], r["whole"]["cost"])


def test_two_big_parts_get_loose_pins_and_both_stay_flat(mono):
    _tmp, r = mono
    joints = {frozenset((j["a_objects"][0], j["b_objects"][0])): j for j in r["joints"]}
    roof = joints[frozenset(("Body", "Roof"))]
    assert roof["type"] == "dowel" and roof["count"] >= 2
    assert r["dowels"]["count"] >= 2 and r["dowels"]["file"]


def test_a_small_part_gets_a_keyed_peg_of_its_own_instead_of_glue(cmd, mono):
    tmp, r = mono
    joints = {j["b_objects"][0]: j for j in r["joints"]}
    assert joints["Lamp"]["type"] == "peg" and joints["Lamp"]["a_objects"][0] == "Body", joints["Lamp"]
    vols = _volumes(cmd, tmp, r)
    assert all(v[1] for k, v in vols.items() if k != "_clash")
    assert vols["Lamp"][0] > 6 * 8 * 6 + 2, "the peg is part of the lamp"
    assert vols["Roof"][0] < 50 * 30 * 15 - 5, "the pin holes took material out of the roof"
    assert vols["_clash"] < 0.5, "only the crush ribs of the peg are wider than the socket"
    assert r["kit"]["joints"].get("glue", 0) == 0, r["kit"]


def test_a_part_with_a_peg_still_prints_without_supports(mono):
    from freecad_bridge import slicing

    tmp, r = mono
    lamp = next(p for p in r["pieces"] if p["objects"][0] == "Lamp")
    sliced = slicing.slice_model(slicing.read_stl(str(tmp / "kit" / lamp["stl"])), [250.0, 250.0, 250.0])
    assert sliced["printable_without_supports"] and not sliced["problems"], sliced
    assert not [f for f in sliced["findings"] if f["kind"] in ("floating", "cantilever")], "the peg points up"


def test_every_print_is_joined_once(mono):
    _tmp, r = mono
    fixed = [p["id"] for p in r["prints"] if not p["moving"]]
    joined = [j["b"] for j in r["joints"] if j["b"] in fixed]
    assert sorted(joined) == sorted(fixed[1:]) or sorted(joined) == sorted(set(fixed) - {r["order"][0]})


EXTRA_PARTS = """
d = App.openDocument(WORK + "/car.FCStd")
for name, shape in (("Badge", Part.makeBox(6, 1.2, 1.0, V(40, -19, 35))),
                    ("Plug", Part.makeBox(8, 8, 10, V(60, 12, 28))),
                    ("Rod", Part.makeCylinder(2, 20, V(70, -18, 37), V(1, 0, 0)))):
    o = d.addObject("Part::Feature", name)
    o.Shape = shape
d.save()
App.closeDocument(d.Name)
COLORS.update(Badge="#1040c0", Plug="#f0a000", Rod="#ffffff")
"""


@pytest.fixture(scope="module")
def ladder(cmd, tmp_path_factory):
    """A badge too narrow for a peg, a plug that sits in the body, and a rod that only touches along a line."""
    tmp = tmp_path_factory.mktemp("ladder")
    return tmp, run(cmd, tmp, printer=MONO, extra=EXTRA_PARTS, moving=False, lang="en")


def test_a_part_too_narrow_for_a_peg_sinks_into_a_pocket(cmd, ladder):
    tmp, r = ladder
    joint = next(j for j in r["joints"] if j["b_objects"][0] == "Badge")
    assert joint["type"] == "pocket", joint
    vols = _volumes(cmd, tmp, r)
    assert vols["Badge"][0] == pytest.approx(6 * 1.2 * (1.0 + joint["depth"]), rel=0.02), "the foot is as deep as the pocket"
    assert vols["_clash"] < 0.5


def test_a_part_that_sits_in_its_host_is_held_by_its_shape_and_gets_a_gap(cmd, ladder):
    tmp, r = ladder
    joint = next(j for j in r["joints"] if j["b_objects"][0] == "Plug")
    assert joint["type"] == "seat" and joint.get("tight") is False, joint
    vols = _volumes(cmd, tmp, r)
    assert vols["Plug"][0] == pytest.approx(8 * 8 * 10, rel=0.01), "the part keeps its shape"
    assert vols["_clash"] < 0.5


def test_a_round_part_that_touches_along_a_line_gets_a_post(cmd, ladder):
    tmp, r = ladder
    joint = next(j for j in r["joints"] if j["b_objects"][0] == "Rod")
    assert joint["type"] == "peg" and r["kit"]["glue"] == [], joint
    vols = _volumes(cmd, tmp, r)
    assert vols["Rod"][1] and vols["Rod"][0] > 3.1416 * 4 * 20 + 1


HOUSE = """
d = App.openDocument(WORK + "/car.FCStd")
for o in list(d.Objects):
    d.removeObject(o.Name)
walls = Part.makeBox(80, 60, 40).cut(Part.makeBox(76, 56, 50, V(2, 2, 2)))
for name, shape in (("Walls", walls), ("Lid", Part.makeBox(84, 64, 3, V(-2, -2, 40))),
                    ("Ball", Part.makeSphere(6, V(40, 30, 8.4)))):
    o = d.addObject("Part::Feature", name)
    o.Shape = shape
d.save()
App.closeDocument(d.Name)
COLORS = {"Walls": "#ffffff", "Lid": "#c8141a", "Ball": "#1450c8"}
"""


def test_a_lid_on_thin_walls_and_a_ball_with_a_hair_of_air_are_plugged(cmd, tmp_path):
    r = run(cmd, tmp_path, extra=HOUSE, moving=False, printer=MONO, lang="en")
    kinds = {j["b_objects"][0]: j["type"] for j in r["joints"]}
    pair = next(j for j in r["joints"] if {"Walls", "Lid"} == {j["a_objects"][0], j["b_objects"][0]})
    assert pair["type"] in ("tongue", "peg", "dowel"), r["joints"]
    assert kinds["Ball"] in ("peg", "loose") and r["kit"]["glue"] == []
    assert all(p["closed"] for p in r["pieces"])


def test_a_part_that_cannot_be_pushed_in_is_printed_in(cmd, tmp_path):
    extra = """
d = App.openDocument(WORK + "/car.FCStd")
core = Part.makeCylinder(4, 20, V(50, -20, 22), V(0, 1, 0)).fuse(Part.makeCylinder(8, 8, V(50, -14, 22), V(0, 1, 0)))
o = d.addObject("Part::Feature", "Rivet")
o.Shape = core
d.Body.Shape = d.Body.Shape.cut(core)
d.save()
App.closeDocument(d.Name)
COLORS["Rivet"] = "#ffffff"
"""
    r = run(cmd, tmp_path, extra=extra, moving=False)
    body = next(p for p in r["prints"] if "Body" in p["objects"])
    assert "Rivet" in body["objects"], "its thick middle is inside the body: no way in"
    assert "Lamp" not in body["objects"], "what can be plugged still is"


def test_a_trapped_part_that_must_stay_separate_is_named_and_not_glued(cmd, tmp_path):
    extra = """
d = App.openDocument(WORK + "/car.FCStd")
core = Part.makeCylinder(4, 20, V(50, -20, 22), V(0, 1, 0)).fuse(Part.makeCylinder(8, 8, V(50, -14, 22), V(0, 1, 0)))
o = d.addObject("Part::Feature", "Rivet")
o.Shape = core
d.Body.Shape = d.Body.Shape.cut(core)
d.save()
App.closeDocument(d.Name)
COLORS["Rivet"] = "#ffffff"
"""
    r = run(cmd, tmp_path, extra=extra, moving=False, printer=MONO, lang="en")       # one colour a print: no printing in
    joint = next(j for j in r["joints"] if j["b_objects"][0] == "Rivet")
    assert joint["type"] == "check" and r["kit"]["no_way_in"] == [joint["b"]], joint
    assert any("Rivet" in w and "no straight way in" in w for w in r["warnings"])


def test_a_part_longer_than_the_bed_is_cut_and_plugged(cmd, tmp_path):
    small = {"name": "Small", "bed": [70, 70, 70], "nozzle": 0.4, "slots": 1, "process": "fdm"}
    r = run(cmd, tmp_path, moving=False, printer=small, lang="en")
    halves = [p for p in r["prints"] if any(n.startswith("Body") for n in p["objects"])]
    assert len(halves) == 2 and all(max(p["size_mm"]) <= 70 for p in halves), halves
    assert all(p["plate"] for p in r["prints"]), [(p["id"], p["size_mm"], p["plate"]) for p in r["prints"]]
    assert not r["kit"]["glue"], r["joints"]
    assert sum(p["volume"] for p in halves) == pytest.approx(100 * 40 * 25, rel=0.02)


def test_the_plan_is_the_same_kit_without_any_file(cmd, tmp_path, ladder):
    _tmp, full = ladder
    r = run(cmd, tmp_path, printer=MONO, extra=EXTRA_PARTS, moving=False, lang="en", plan_only=True)
    assert r["kit"]["joints"] == full["kit"]["joints"] and r["kit"]["prints"] == full["kit"]["prints"]
    assert [p["id"] for p in r["prints"]] == [p["id"] for p in full["prints"]]
    assert sorted(p.name for p in (tmp_path / "kit").iterdir()) == ["report.json"]


def test_wheels_turn_on_axle_pins(pins):
    tmp, r = pins
    assert len(r["moving"]) == 4
    wheel = r["moving"][0]
    assert wheel["type"] == "stub" and wheel["host"] == "Body" and wheel["axle_d"] >= 3
    assert wheel["free_d"] - wheel["axle_d"] == pytest.approx(0.4) and wheel["press_d"] - wheel["axle_d"] == pytest.approx(0.1)
    assert (tmp / "kit" / r["axles"]["file"]).is_file() and r["axles"]["count"] == 4


def test_moving_parts_are_never_joined_with_pins_to_their_host(pins):
    _tmp, r = pins
    for j in r["joints"]:
        names = {*j["a_objects"], *j["b_objects"]}
        assert not ({"Body"} & names and any(n.startswith(("Tyre", "Rim")) for n in names)), j


def test_glue_mode_has_no_pins_but_keeps_the_axles(cmd, tmp_path):
    r = run(cmd, tmp_path, join="glue", printer=MONO)
    assert r["dowels"]["count"] == 0 and r["joints"] and all(j["type"] == "glue" for j in r["joints"])
    assert r["axles"]["count"] == 4


def test_a_one_colour_printer_still_gets_a_plate_per_colour(mono):
    _tmp, r = mono
    assert r["whole"]["colors"] == 1 and len({p["color_name"] for p in r["plates"]}) >= 3
    assert all(len(p["colors"]) == 1 for p in r["plates"])


def test_too_small_a_printer_is_named(cmd, tmp_path):
    printer = {"name": "Tiny", "bed": [60, 60, 60], "nozzle": 0.4, "slots": 1, "process": "fdm"}
    r = run(cmd, tmp_path, printer=printer)
    assert r["whole"]["fits"] is False
    assert any("Body" in w for w in r["warnings"])


def test_the_guide_data_lists_every_piece_and_step(pins):
    tmp, r = pins
    ids = {p["id"] for p in r["prints"]}
    assert set(r["order"]) == ids and {p["print"] for p in r["pieces"]} == ids
    assert (tmp / "kit" / r["report"]).is_file()
    for mesh in r["pieces"]:
        data = json.loads((tmp / "kit" / mesh["preview"]).read_text())
        assert data["verts"] and data["tris"]


def test_an_axle_object_turns_in_its_host_and_sits_tight_in_the_wheels(cmd, tmp_path):
    extra = """
d = App.openDocument(WORK + "/car.FCStd")
ax = d.addObject("Part::Feature", "Axle_F")
ax.Shape = Part.makeCylinder(1, 61, V(20, -30.5, 12), V(0, 1, 0))
d.save()
App.closeDocument(d.Name)
COLORS["Axle_F"] = "#808080"
MOVING = [{"objects": ["Tyre_" + n, "Rim_" + n], "axis": "y", "axle": "Axle_F"} for n in ("FL", "FR")]
"""
    r = run(cmd, tmp_path, extra=extra)
    wheels = r["moving"]
    assert {w["type"] for w in wheels} == {"through"} and wheels[0]["axle_d"] >= 3
    assert r["axles"]["count"] == 1 and not any("Axle_F" in p["objects"] for p in r["pieces"])


def test_the_bores_fit_an_axle_that_is_thicker_than_usual(cmd, tmp_path):
    extra = """
d = App.openDocument(WORK + "/car.FCStd")
ax = d.addObject("Part::Feature", "Axle_F")
ax.Shape = Part.makeCylinder(2.5, 61, V(20, -30.5, 12), V(0, 1, 0))
hole = Part.makeCylinder(2.6, 100, V(20, -50, 12), V(0, 1, 0))
d.Rim_FR.Shape = d.Rim_FR.Shape.cut(hole)
d.save()
App.closeDocument(d.Name)
COLORS["Axle_F"] = "#808080"
MOVING = [{"objects": ["Tyre_" + n, "Rim_" + n], "axis": "y", "axle": "Axle_F"} for n in ("FL", "FR")]
"""
    r = run(cmd, tmp_path, extra=extra)
    assert r["axles"]["items"][0]["d"] == pytest.approx(5.0, abs=0.01)
    for wheel in r["moving"]:
        assert wheel["axle_d"] == pytest.approx(5.0, abs=0.01)
        assert wheel["press_d"] == pytest.approx(5.1, abs=0.01) and wheel["free_d"] == pytest.approx(5.4, abs=0.01)


def _part_names(path):
    return zipfile.ZipFile(path).read("Metadata/model_settings.config").decode()


def _same_colour(extra_part=""):
    return f"""
d = App.openDocument(WORK + "/car.FCStd")
{extra_part}
d.save()
App.closeDocument(d.Name)
COLORS["Roof"] = COLORS["Body"]
"""


def test_two_big_parts_of_one_colour_become_one_print(cmd, tmp_path):
    r = run(cmd, tmp_path, extra=_same_colour(), moving=False)
    one = next(p for p in r["prints"] if "Body" in p["objects"])
    assert "Roof" in one["objects"]


def test_parts_of_one_colour_stay_apart_only_when_together_they_miss_the_bed(cmd, tmp_path):
    printer = {"name": "Small", "bed": [110, 110, 110], "nozzle": 0.4, "slots": 4, "process": "fdm"}
    extra = _same_colour('o = d.addObject("Part::Feature", "Tail")\no.Shape = Part.makeBox(100, 40, 25, V(100, -20, 10))')
    extra += 'COLORS["Tail"] = COLORS["Body"]\n'
    r = run(cmd, tmp_path, extra=extra, moving=False, printer=printer)
    with_body = next(p for p in r["prints"] if "Body" in p["objects"])
    assert "Tail" not in with_body["objects"], "200 mm together does not fit a 110 mm bed"
    assert "Roof" in with_body["objects"], "what does fit is still joined"


def test_parts_that_only_nearly_touch_are_not_fused_into_one_body(cmd, tmp_path):
    extra = _same_colour('o = d.addObject("Part::Feature", "Near")\no.Shape = Part.makeBox(5, 40, 25, V(100.02, -20, 10))')
    extra += 'COLORS["Near"] = COLORS["Body"]\n'
    r = run(cmd, tmp_path, extra=extra, moving=False)
    assert "Near" not in next(p for p in r["pieces"] if "Body" in p["objects"])["objects"]
    assert "Near" in next(p for p in r["prints"] if "Body" in p["objects"])["objects"], "they still print together"


def test_moving_parts_stay_movable_on_one_print_of_everything_else(pins):
    tmp, r = pins
    t = r["together"]
    kit = tmp / "kit"
    names = _part_names(kit / t["file"])
    assert "Body" in names and "Tyre" not in names and "Rim" not in names
    assert t["fits"] is True and t["colors"] >= 3
    wheels = "".join(_part_names(kit / f) for f in t["moving_files"])
    assert all(f"Tyre_{n}" in wheels and f"Rim_{n}" in wheels for n in ("FL", "RL", "FR", "RR"))
    assert (kit / t["axles"]["file"]).is_file() and t["axles"]["count"] == 4


def test_the_one_print_has_the_axle_sockets_but_no_pin_holes(cmd, pins):
    tmp, r = pins
    t = r["together"]
    code = (f"import Mesh\nm = Mesh.Mesh({str(tmp / 'kit' / t['stl'])!r})\n_result = abs(m.Volume)\n")
    solid = 100 * 40 * 25 + 50 * 30 * 15 + 6 * 8 * 6 + 90 * 40 * 0.3 - 50 * 30 * 0.3  # the stripe sinks into the roof
    volume = score.run_freecad(code, cmd)
    assert solid - 4 * 3.2 * 3.2 * 3.15 * 20 < volume < solid - 4 * 10, "four sockets out of the body and nothing else"
    assert all(m["type"] == "stub" for m in t["moving"])


def test_without_moving_parts_the_whole_model_is_already_the_one_print(cmd, tmp_path):
    assert run(cmd, tmp_path, moving=False)["together"] is None


def test_the_order_builds_the_fixed_parts_before_the_wheels(pins):
    _tmp, r = pins
    moving = {p["id"] for p in r["prints"] if p["moving"]}
    first_moving = min(r["order"].index(i) for i in moving)
    assert all(r["order"].index(p["id"]) < first_moving for p in r["prints"] if not p["moving"])
    for m in r["moving"]:
        assert m["hub"], m


def test_a_long_part_prints_lying_on_a_real_base_not_standing_on_its_nose(mono):
    _tmp, r = mono
    body = next(p for p in r["pieces"] if p["objects"][0] == "Body")
    assert body["size_mm"][2] < 60, body["size_mm"]


def test_each_part_says_whether_it_needs_support(mono):
    _tmp, r = mono
    assert all(isinstance(p["support"], bool) for p in r["prints"])
    roof = next(p for p in r["prints"] if p["objects"][0] == "Roof")
    assert roof["support"] is False, "a block lies flat"


def test_an_english_export_has_english_file_names(cmd, tmp_path):
    r = run(cmd, tmp_path, lang="en", printer=MONO)
    names = [r["whole"]["file"], r["dowels"]["file"], r["axles"]["file"], *(p["file"] for p in r["plates"])]
    assert all(not any(w in n for w in ("Stifte", "Achsen", "komplett", "Platten", "Teile")) for n in names), names
    assert {p["color_name"] for p in r["plates"]} >= {"Green", "Black", "Silver"}


def test_merging_shades_brings_a_model_within_the_slots_when_the_user_asks(cmd, tmp_path):
    two = {"name": "Duo", "bed": [250, 250, 250], "nozzle": 0.4, "slots": 2, "process": "fdm"}
    apart = run(cmd, tmp_path / "a", printer=two, moving=False, plan_only=True, lang="en")
    merged = run(cmd, tmp_path / "b", printer=two, moving=False, plan_only=True, lang="en", merge=True)
    def main(r):
        return set(next(p for p in r["prints"] if "Body" in p["objects"])["objects"])

    assert apart["kit"]["colours"] == 4 and len(main(apart)) < 4 and "merged_colours" not in apart["kit"]
    assert merged["kit"]["colours"] == 2 and main(merged) >= {"Body", "Roof", "Stripe"}, merged["kit"]
    assert len(merged["kit"]["merged_colours"]) == 2 and all(m["from"] != m["to"] for m in merged["kit"]["merged_colours"])


OVERLAPS = """
d = App.openDocument(WORK + "/car.FCStd")
for name, shape in (("Bar", Part.makeBox(4, 60, 4, V(50, -30, 20))),            # straight through, no corner inside
                    ("Knob", Part.makeSphere(3, V(10, 0, 35))),                 # half in the body
                    ("Core", Part.makeBox(6, 6, 6, V(80, -3, 15))),             # wholly inside
                    ("Shelf", Part.makeBox(10, 10, 4, V(-10, 0, 12)))):         # only touches
    d.addObject("Part::Feature", name).Shape = shape
    COLORS[name] = "#ff8800"
"""


def test_overlaps_of_every_kind_are_taken_out_of_the_bigger_part(cmd, tmp_path):
    code = (f"import sys\nsys.path.insert(0, {str(ADDON)!r})\nWORK = {str(tmp_path)!r}\n" + MODEL + OVERLAPS
            + "from claudebridge.printkit import engine\n"
            "d = App.openDocument(WORK + '/car.FCStd')\n"
            "items = engine._load(d, COLORS)\n"
            "asked = []\nreal = engine._cut_all\n"
            "engine._cut_all = lambda big, tools: asked.append((big.name, sorted(t.name for t in tools))) or real(big, tools)\n"
            "before = {i.name: i.shape.Volume for i in items}\n"
            "engine._clean_overlaps(items, [], 'en', lambda *a: None)\n"
            "worst = max(a.shape.common(b.shape).Volume for n, a in enumerate(items) for b in items[n + 1:])\n"
            "_result = {'worst': worst, 'asked': asked, 'body': before['Body'] - next(i.shape.Volume for i in items if i.name == 'Body')}\n")
    r = score.run_freecad(code, cmd)
    assert r["worst"] < 1e-3, r
    assert r["asked"] == [["Body", ["Bar", "Core", "Knob"]]], "one cut with all that overlap, and none for what only touches"
    assert 640 + 216 + 50 < r["body"] < 640 + 216 + 60, r


def test_overhangs_are_measured_on_few_triangles_even_after_a_fine_look(cmd, tmp_path):
    """FreeCAD hands out the fine triangles a shape already has when coarse ones are asked for."""
    code = (f"import sys\nsys.path.insert(0, {str(ADDON)!r})\nimport Part\nfrom claudebridge.printkit import pieces\n"
            "from claudebridge.printkit.common import Item, Piece, V\n"
            "b = Part.makeBox(20, 20, 8)\nb = b.makeFillet(1.0, b.Edges)\n"
            "t = Part.makeBox(30, 30, 4, V(-5, -5, 8))\n"
            "p, q = Piece([Item('a', 'a', '#000', b)]), Piece([Item('t', 't', '#fff', t)])\np.id, q.id = 'a', 't'\n"
            "fine = len(p.surface.tris)\n"
            "_result = {'fine': fine, 'coarse': len(pieces._triangles(p)), 'alone': pieces._overhang([q], V(0, 0, 1)),\n"
            "           'on_top': pieces._overhang([p, q], V(0, 0, 1)), 'turned': pieces._overhang([p, q], V(0, 0, -1))}\n")
    r = score.run_freecad(code, cmd)
    assert r["coarse"] < r["fine"] / 3, r
    assert r["alone"] == 0.0 and r["on_top"] > 0.05 and r["turned"] < r["on_top"], r


def test_one_socket_that_cannot_be_cut_does_not_hold_up_the_others(cmd):
    """The batch is halved down to the one to blame; before, every socket of the host was then cut by itself."""
    code = (f"import sys\nsys.path.insert(0, {str(ADDON)!r})\nimport Part\nfrom claudebridge.printkit import joints\n"
            "from claudebridge.printkit.common import Item, Piece, V\n"
            "big = Piece([Item('a', 'a', '#000', Part.makeBox(200, 20, 10))])\n"
            "jobs = [{'n': n, 'cuts': [Part.makeBox(4, 4, 4, V(5 + 12 * n, 5, 8))]} for n in range(15)]\n"
            "jobs[6]['cuts'] = [Part.makeBox(190, 18, 9, V(5, 1, 0.5))]\n"             # takes more than half of the host
            "asked = []\nreal = joints._taken\n"
            "joints._taken = lambda shape, tool: asked.append(len(tool)) or real(shape, tool)\n"
            "bad = joints._sockets(big, jobs, True)\n"
            "_result = {'bad': [j['n'] for j in bad], 'asked': len(asked), 'volume': big.shape.Volume}\n")
    r = score.run_freecad(code, cmd)
    assert r["bad"] == [6] and r["asked"] <= 9, r
    assert abs(r["volume"] - (200 * 20 * 10 - 14 * 32)) < 1e-3, "all the others are cut"


SIGN = """
d = App.newDocument("Sign")
def letters(width):
    out = Part.makeBox(width, 8, 0.6, V(5, 4, 0))
    for y in (4, 7.6, 12 - width):                      # an E, face down on the bed
        out = out.fuse(Part.makeBox(5, width, 0.6, V(5, y, 0)))
    return out.removeSplitter()
for name, x, shape in (("Fine", 0, letters(0.4)), ("Medium", 12, letters(0.8)), ("Bold", 24, letters(1.2))):
    shape.translate(V(x, 0, 0))
    o = d.addObject("Part::Feature", name)
    o.Shape = shape
plate = d.addObject("Part::Feature", "Plate")
plate.Shape = Part.makeBox(40, 16, 3).cut([d.getObject(n).Shape for n in ("Fine", "Medium", "Bold")])
d.recompute()
d.saveAs(WORK + "/car.FCStd")
App.closeDocument(d.Name)
COLORS = {"Plate": "#101010", "Fine": "#ffffff", "Medium": "#ffffff", "Bold": "#ffffff"}
"""


@pytest.fixture(scope="module")
def sign(cmd, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sign")
    return tmp, run(cmd, tmp, moving=False, extra=SIGN, lang="en")


def test_letters_narrower_than_the_line_are_named_and_the_3mf_prints_them(sign):
    tmp, r = sign
    assert r["line_mm"] == {"first_layer": 0.5, "above": 0.42}
    named = {w.split(":")[0]: w for w in r["warnings"] if "mm wide" in w}
    assert "only 0.4 mm wide" in named["Fine"] and "0.5 mm" in named["Fine"] and "may be missing" in named["Fine"]
    assert "0.8 mm wide" in named["Medium"] and "gaps" in named["Medium"] and "Bold" not in named
    assert all(len(w) <= 200 for w in named.values()), "Claude sees 200 characters of a warning"
    assert {"Fine", "Medium"} <= set(r["fine_first_layer"])
    cfg = _part_names(tmp / "kit" / r["whole"]["file"])
    assert 'key="wall_generator" value="arachne"' in cfg
    assert "elefant_foot" not in cfg, "inlaid letters are not shrunk, and the plate's edge should stay as the user has it"


def test_a_model_without_fine_strokes_keeps_the_users_slicer_settings(pins):
    tmp, r = pins
    assert not [w for w in r["warnings"] if "Striche" in w]
    assert "wall_generator" not in _part_names(tmp / "kit" / r["whole"]["file"])


def test_a_letter_that_is_a_print_of_its_own_keeps_its_width_on_the_bed(cmd, tmp_path):
    extra = """
d = App.newDocument("Letter")
o = d.addObject("Part::Feature", "Letter")
o.Shape = Part.makeBox(0.8, 12, 0.6).fuse(Part.makeBox(8, 0.8, 0.6)).removeSplitter()
d.recompute()
d.saveAs(WORK + "/car.FCStd")
App.closeDocument(d.Name)
COLORS = {"Letter": "#ffffff"}
"""
    r = run(cmd, tmp_path, moving=False, extra=extra, lang="en")
    assert 'key="elefant_foot_compensation" value="0"' in _part_names(tmp_path / "kit" / r["whole"]["file"])
