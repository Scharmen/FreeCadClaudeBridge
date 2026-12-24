# ruff: noqa: E501
"""The kit's decisions without FreeCAD: which bodies print together, what a colour costs, how prints join."""

from claudebridge.printkit import plan

BED = [250.0, 250.0, 250.0]


def body(pid, color, volume, lo=(0, 0, 0), hi=(10, 10, 10)):
    return {"id": pid, "color": color, "volume": volume, "lo": list(lo), "hi": list(hi)}


def ids(prints):
    return [sorted(p) for p in prints]


def test_a_colour_that_runs_up_the_part_is_a_part_of_its_own():
    bodies = [body("body", "green", 100, hi=(100, 40, 30)), body("window", "grey", 30, (20, 0, 5), (60, 2, 25))]
    assert ids(plan.group_prints(bodies, [("body", "window")], 4, BED, up="z")) == [["body"], ["window"]], "100 layers of changes"


def test_a_flat_detail_is_printed_into_its_host():
    bodies = [body("body", "green", 100, hi=(100, 40, 30)), body("badge", "red", 3, (20, 10, 29.2), (40, 20, 30))]
    assert ids(plan.group_prints(bodies, [("body", "badge")], 4, BED)) == [["badge", "body"]], "four layers"
    assert ids(plan.group_prints(bodies, [("body", "badge")], 1, BED)) == [["body"], ["badge"]], "one filament at a time"


def test_a_flat_detail_on_a_side_counts_when_that_side_may_lie_on_the_bed():
    bodies = [body("wall", "white", 100, hi=(100, 8, 80)), body("panel", "red", 9, (10, -1, 10), (60, 0, 60))]
    assert ids(plan.group_prints(bodies, [("wall", "panel")], 4, BED)) == [["panel", "wall"]]
    assert min("xyz", key=lambda a: plan.axis_cost(bodies, a)) == "y"
    refused = plan.group_prints(bodies, [("wall", "panel")], 4, BED, allowed=lambda group, new, axis: False)
    assert ids(refused) == [["wall"], ["panel"]], "the geometry has the last word"


def test_many_details_on_the_same_layers_are_printed_in_and_a_single_one_is_plugged():
    host = body("body", "#ffffff", 100, hi=(200, 60, 40))
    def windows(n):
        return [body(f"w{i:02}", "#202020", 5, (10 * i, 0, 10), (10 * i + 8, 1, 20)) for i in range(n)]

    def kit(n):
        return plan.group_prints([host, *windows(n)], [("body", f"w{i:02}") for i in range(n)], 4, BED, up="z")

    assert len(kit(1)) == 2, "50 layers of changes for one part: plug it"
    assert len(kit(16)) == 1, "the same 50 layers save sixteen parts: print them in"


def test_a_detail_without_room_for_a_joint_is_printed_in():
    bodies = [body("body", "#ffffff", 100, hi=(100, 40, 30)), body("trim", "#202020", 3, (20, 0, 5), (60, 1, 15))]
    touching = [("body", "trim")]
    assert len(plan.group_prints(bodies, touching, 4, BED, up="z")) == 2
    assert len(plan.group_prints(bodies, touching, 4, BED, up="z", saving=lambda _i: plan.NO_JOINT_MIN)) == 1


def test_flushing_follows_the_slicers_rule():
    to_white, to_black = plan.flush_mm3("#000000", "#ffffff"), plan.flush_mm3("#ffffff", "#000000")
    assert round(to_white) == 560 + plan.NOZZLE_MM3 and round(to_black) == 80 + plan.NOZZLE_MM3
    assert plan.flush_mm3("#c8141a", "#c8141a") == 60 + plan.NOZZLE_MM3, "never less than the floor"
    layers = plan.color_layers([("#000000", 0.0, 2.0), ("#ffffff", 0.0, 2.0)])
    assert layers["changes"] == 10 and layers["mixed_layers"] == 10, "each layer begins with the colour the last one ended on"


def test_colours_stacked_in_height_change_once():
    assert plan.color_layers([("white", 0.0, 20.0), ("red", 20.0, 40.0)])["changes"] == 1
    bodies = [body("base", "white", 100, hi=(50, 50, 20)), body("top", "red", 90, (0, 0, 20), (50, 50, 40))]
    assert ids(plan.group_prints(bodies, [("base", "top")], 4, BED)) == [["base", "top"]]


def test_with_one_slot_every_body_is_its_own_print():
    bodies = [body("body", "green", 100), body("roof", "black", 30)]
    assert ids(plan.group_prints(bodies, [("body", "roof")], 1, BED)) == [["body"], ["roof"]]


def test_touching_bodies_of_one_colour_are_one_print():
    bodies = [body("body", "white", 100), body("lamp", "red", 3), body("trim", "white", 1)]
    assert ids(plan.group_prints(bodies, [("body", "lamp"), ("body", "trim")], 4, BED)) == [["body", "trim"], ["lamp"]]


def test_bodies_that_together_miss_the_bed_stay_apart():
    bodies = [body("a", "red", 100, (0, 0, 0), (100, 40, 25)), body("b", "red", 90, (100, 0, 0), (200, 40, 25)),
              body("c", "blue", 5, (40, 0, 25), (60, 40, 30))]
    prints = plan.group_prints(bodies, [("a", "b"), ("a", "c")], 4, [110, 110, 110])
    assert ids(prints) == [["a", "c"], ["b"]]


def test_bodies_that_do_not_touch_are_separate_prints():
    assert len(plan.group_prints([body("a", "red", 5), body("b", "red", 4)], [], 4, BED)) == 2


def test_a_plate_has_one_main_colour():
    colours = {"body": ["white", "red"], "black1": ["black"], "white2": ["white"], "black2": ["black"], "red": ["red"],
               "white3": ["white", "blue", "green", "gold"]}
    assert plan.plate_groups(colours, 4) == [["body", "white2"], ["black1", "black2"], ["red"], ["white3"]]


def test_what_the_colour_changes_cost():
    cost = plan.change_cost(300)
    assert cost["changes"] == 300 and 5 <= cost["hours"] <= 12
    assert plan.change_cost(0) == {"changes": 0, "purge_g": 0, "hours": 0.0}


def test_a_part_that_stands_free_is_not_glued():
    t = plan.TEXT["en"]
    lines = plan.step_lines(t, "rug", [{"a": "rug", "b": "rug", "type": "loose", "count": 0}], {"body"}, {"rug": "Rug"}, {}, set())
    assert len(lines) == 1 and "Rug" in lines[0] and "glue" not in lines[0].lower()


def test_colour_on_few_layers_is_cheap_and_a_stripe_up_the_height_is_not():
    inlay = plan.color_layers([("white", 0.0, 20.0), ("red", 19.6, 20.0)])
    assert (inlay["layers"], inlay["mixed_layers"], inlay["changes"]) == (100, 2, 2)
    stripe = plan.color_layers([("white", 0.0, 20.0), ("red", 0.0, 20.0), ("blue", 10.0, 20.0)])
    assert stripe["mixed_layers"] == 100 and stripe["changes"] == 150
    assert plan.color_layers([("white", 0.0, 5.0), ("white", 2.0, 8.0)])["changes"] == 0, "one colour, no change"


def test_every_print_is_joined_once_and_plugged_joints_win_over_glue():
    volume = {"roof": 100, "base": 90, "slab": 50, "lamp": 2, "alone": 3}
    edges = [("slab", "roof", True), ("slab", "base", False), ("base", "roof", False), ("lamp", "roof", True),
             ("lamp", "slab", False)]
    order, chosen, loose = plan.join_tree(volume, edges)
    assert order[0] == "roof" and set(order) == set(volume) and loose == ["alone"]
    assert sorted(chosen) == [1, 2, 4], "three joints for four prints, none of them glued"
    assert order.index("base") < order.index("slab") < order.index("lamp")


def test_glue_is_taken_only_when_a_print_cannot_be_plugged_anywhere():
    order, chosen, loose = plan.join_tree({"body": 9, "rod": 1}, [("rod", "body", True)])
    assert order == ["body", "rod"] and chosen == [0] and loose == []


def test_a_wheel_is_built_from_its_hub():
    order, _chosen, _loose = plan.join_tree({"tyre": 9, "rim": 4}, [("rim", "tyre", False)], start="rim")
    assert order == ["rim", "tyre"]


def test_the_summary_says_what_the_user_prints_and_what_still_needs_glue():
    report = {
        "prints": [{"id": "Body", "pieces": ["Body", "Trim"], "color_names": ["White", "Black"], "size_mm": [100, 40, 30],
                    "mixed_layers": 4, "changes": 4, "moving": False, "support": True},
                   {"id": "Lamp", "pieces": ["Lamp"], "color_names": ["Red"], "size_mm": [5, 4, 3], "mixed_layers": 0,
                    "changes": 0, "moving": False, "support": False},
                   {"id": "Badge", "pieces": ["Badge"], "color_names": ["Blue"], "size_mm": [12, 4, 3],
                    "mixed_layers": 0, "changes": 0, "moving": False, "support": False}],
        "pieces": [{}, {}, {}, {}],
        "joints": [{"a": "Body", "b": "Lamp", "type": "peg"}, {"a": "Body", "b": "Badge", "type": "glue",
                                                              "why": "no flat face with room"}],
        "painted": ["Stripe"], "moving": [], "warnings": [], "colors": 4,
    }
    s = plan.kit_summary(report)
    assert s["prints"] == 3 and s["bodies"] == 4 and s["colours"] == 4 and s["joints"] == {"peg": 1, "glue": 1}
    assert s["glue"] == [{"part": "Badge", "on": "Body", "why": "no flat face with room"}]
    assert s["small_loose_parts"] == ["Lamp"], "under 8 mm and printed on its own"
    assert s["colour_change_layers"] == 4 and s["painted"] == ["Stripe"] and s["needs_support"] == ["Body"]
    assert s["print_list"][0] == {"print": "Body", "bodies": 2, "colours": ["White", "Black"], "size_mm": [100, 40, 30]}


def test_the_guide_never_asks_for_glue_on_a_plugged_joint():
    for lang, words in (("en", ("glue",)), ("de", ("kleb",))):
        for kind in ("peg", "tongue", "pocket", "seat", "dowel", "hook", "rest", "check", "loose", "turning"):
            line = plan.TEXT[lang]["add_" + kind].lower().replace("do not glue", "").replace("nicht kleben", "")
            assert not any(w in line for w in words), (lang, kind, line)


def test_the_guide_has_a_sentence_for_every_kind_of_joint():
    t = plan.TEXT["en"]
    name = {"body": "Body", "lamp": "Lamp"}
    for kind, word in (("peg", "peg"), ("tongue", "groove"), ("pocket", "pocket"), ("seat", "seat"), ("dowel", "pin"), ("glue", "Glue")):
        lines = plan.step_lines(t, "lamp", [{"a": "body", "b": "lamp", "type": kind, "count": 1}], {"body"}, name, {}, set())
        assert len(lines) == 1 and word in lines[0] and "Lamp" in lines[0] and "Body" in lines[0], lines


def test_a_wheel_is_never_glued():
    name = {"rim": "Rim", "tyre": "Tyre"}
    bored = {"type": "through", "axle": "AxleF", "hub": [], "pieces": ["rim"]}           # its own bore: nothing to cut
    for lang, no_glue, word in (("en", "o not glue", "turn"), ("de", "icht kleben", "dreh")):
        t = plan.TEXT[lang]
        done: set[str] = set()
        lines = plan.step_lines(t, "rim", [], {"body"}, name, {"rim": bored}, done)
        assert len(lines) == 2 and "AxleF" in lines[0] and "AxleF" in lines[1] and no_glue in lines[1], lines
        assert len(plan.step_lines(t, "rim", [], {"body"}, name, {"rim": bored}, done)) == 1, "the axle goes in once"
        for spin in ({"type": "none", "hub": []}, {"type": "stub", "host": "Body", "hub": ["other"]}):
            lines = plan.step_lines(t, "tyre", [], {"body"}, name, {"tyre": spin}, set())
            assert len(lines) == 1 and "Tyre" in lines[0] and no_glue in lines[0] and word in lines[0], lines


def test_the_kit_is_worked_out_without_any_slicer_program_or_connection():
    import ast
    from pathlib import Path

    folder = Path(plan.__file__).parent
    allowed = {"subprocess": {"dialog.py"}}                # only to start FreeCAD's own freecadcmd
    for file in folder.glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [
                node.module or ""] if isinstance(node, ast.ImportFrom) else []
            for name in names:
                assert name.split(".")[0] not in {"socket", "urllib", "http", "requests", "ssl", "ftplib"}, (file.name, name)
                assert name != "subprocess" or file.name in allowed["subprocess"], (file.name, name)


def test_one_print_is_advised_unless_its_changes_cost_more_than_the_plugging():
    few, many = {"minutes": 30.0}, {"minutes": 900.0}
    assert plan.one_print_or_kit(few, 0.0, 5, True) == "one", "nothing to put together is best"
    assert plan.one_print_or_kit(many, 20.0, 5, True) == "kit"
    assert plan.one_print_or_kit(few, 0.0, 5, False) == "kit", "too many colours or too big"


def test_a_wheel_is_put_together_before_it_goes_on_the_axle():
    t = plan.TEXT["en"]
    name = {"body": "Body", "rim": "Rim", "tyre": "Tyre"}
    wheel = {"type": "through", "axle": "Axle", "hub": ["rim"], "pieces": ["rim", "tyre"]}
    moving = {"rim": wheel, "tyre": wheel}
    joints = [{"a": "rim", "b": "tyre", "type": "seat", "count": 1}]
    done: set[str] = set()
    first = plan.step_lines(t, "rim", joints, {"body"}, name, moving, done)
    assert len(first) == 1 and "Rim" in first[0] and "Axle" not in first[0]
    second = plan.step_lines(t, "tyre", joints, {"body", "rim"}, name, moving, done)
    assert ["Tyre" in second[0], "Slide Axle" in second[1], "Rim" in second[2]] == [True] * 3, second
