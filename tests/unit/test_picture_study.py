"""Reading details from a reference picture: dark places, raised or recessed, and what is not there."""

import asyncio
import io
import json

import numpy as np
import pytest
from pictures import relief
from PIL import Image

from freecad_bridge import mcp_server, platforms
from freecad_bridge import picture_study as study


def gray(img):
    return np.asarray(img.convert("L"), float)


def patch(a, box):
    h, w = a.shape
    return a[int(box[1] * h):int(box[3] * h), int(box[0] * w):int(box[2] * w)]


def saved(tmp_path, name="p.png", **kw):
    img, truth = relief.plate(**kw)
    img.save(tmp_path / name)
    return str(tmp_path / name), truth


# ---------- the enhanced pictures

def test_details_in_a_shadow_become_as_visible_as_those_in_the_light():
    img, truth = relief.plate(mode="shadow")
    detail = gray(study.detail_view(img))
    before = gray(img)
    dark = [t for t in truth if t["box"] and t["box"][0] > .72]
    assert len(dark) == 3
    for t in dark:
        assert np.ptp(np.percentile(patch(before, t["box"]), [2, 98])) < 30
        assert np.ptp(np.percentile(patch(detail, t["box"]), [2, 98])) > 60, t


def test_the_brightened_picture_keeps_colours_and_light_parts():
    red = np.zeros((200, 300, 3), np.uint8)
    red[:, :150] = (40, 6, 6)
    red[:, 150:] = (220, 210, 40)
    out = np.asarray(study.even_light(Image.fromarray(red)), float)
    left, right = out[100, 40], out[100, 260]
    assert left[0] > 60 and left[0] > 2.5 * left[1], "still red, but lighter"
    assert right.max() < 256 and right[0] > 170 and right[2] < right[0] * .5


@pytest.mark.parametrize("light", list(relief.LIGHTS))
@pytest.mark.parametrize("mode", ["good", "dark"])
def test_with_the_light_known_the_height_guess_tells_raised_from_recessed(light, mode):
    img, truth = relief.plate(seed=7, mode=mode, light=light)
    guess = gray(study.height_guess(img, light))
    right = 0
    for t in truth:
        inside = patch(guess, t["box"])
        h, w = inside.shape
        core = inside[h // 2 - 4:h // 2 + 4, w // 4:3 * w // 4].mean()
        x0, y0, x1, y1 = t["box"]
        wide = patch(guess, [x0 - .03, y0 - .04, x1 + .03, y1 + .04])
        rim = np.concatenate((wide[:8].ravel(), wide[-8:].ravel())).mean()
        right += (core > rim) == (t["side"] > 0)
    assert right >= 11, f"{right} of 12"


@pytest.mark.parametrize("light", list(relief.LIGHTS))
def test_one_known_shape_gives_the_side_the_light_comes_from(tmp_path, light):
    path, truth = saved(tmp_path, seed=7, mode="shadow", light=light)
    want = np.array(study.LIGHTS[light])
    for t in [t for t in truth if t["kind"] in ("disc", "panel")][:5]:
        found = study.find_light(path, t["box"], "raised" if t["side"] > 0 else "recessed")
        if t["cell"] == 9:
            assert found is None, "the edge of the shadow runs through this one"
            continue
        assert found and float(np.dot(study.LIGHTS[found], want)) > .6, (t, found)


def test_a_place_without_shading_gives_no_light(tmp_path):
    Image.new("RGB", (900, 600), (120, 120, 120)).save(tmp_path / "flat.png")
    assert study.find_light(tmp_path / "flat.png", [.2, .2, .4, .4], "raised") is None


# ---------- what the picture cannot show

def test_places_without_information_are_marked_and_real_details_are_not():
    img, truth = relief.plate(mode="jpeg", empty=(0, 5, 10))
    mask = study.unreliable(img)
    assert mask.mean() > .5
    img, truth = relief.plate(mode="good")
    assert study.unreliable(img).mean() < .02
    img, truth = relief.plate(mode="shadow")
    mask = study.unreliable(img)
    for t in truth:
        assert patch(mask, t["box"]).mean() < .3, "a feature that can be read is not crossed out"


@pytest.mark.parametrize("mode, word", [("dark", "dark"), ("blurred", "blurred")])
def test_the_quality_report_names_the_problem(tmp_path, mode, word):
    path, _ = saved(tmp_path, mode=mode)
    report = study.overview(path)[0]
    assert any(word in t["problems"] for t in report["tiles"].values()), report
    assert "better_picture" in report
    good = study.overview(saved(tmp_path, "g.png", mode="good")[0])[0]
    assert "better_picture" not in good and not any(t["problems"] for t in good["tiles"].values())


def test_an_overexposed_picture_is_named(tmp_path):
    Image.new("RGB", (900, 600), "white").save(tmp_path / "w.png")
    assert "overexposed" in study.overview(tmp_path / "w.png")[0]["tiles"]["A1"]["problems"]


# ---------- the sheets

def test_the_overview_has_tiles_that_can_be_opened(tmp_path):
    path, _ = saved(tmp_path, size=(2400, 1800))
    report, png = study.overview(path)
    img = Image.open(io.BytesIO(png))
    assert max(img.size) > 1300 and set(report["look_closer"]) <= set(report["tiles"])
    x0, y0, x1, y1 = study.tile_box("B2", report["tiles"])
    assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
    a1, a2 = study.tile_box("A1", report["tiles"]), study.tile_box("A2", report["tiles"])
    assert a1[2] > a2[0], "tiles overlap, so nothing falls on a cut"
    with pytest.raises(ValueError):
        study.tile_box("Z9", report["tiles"])


def test_a_close_up_comes_from_the_original_pixels_and_fits_claudes_limits(tmp_path):
    path, _ = saved(tmp_path, size=(2600, 1950))
    for crop, light in (([0, 0, 1, 1], "top-left"), ([.1, .1, .2, .2], None), ([0, .4, 1, .5], None),
                        ([.4, 0, .5, 1], "left")):
        report, data = study.close_up(path, crop, light)
        img = Image.open(io.BytesIO(data))
        assert max(img.size) <= 2576
        assert -(-img.width // 28) * -(-img.height // 28) <= 4784
        assert report["panels"][:3] == ["picture", "brightened", "detail"]
        assert ("height guess" in report["panels"]) == bool(light)
    small = study.close_up(path, [.4, .4, .45, .45])[0]
    assert small["enlarged"] > 1.5


def test_any_picture_format_and_size_works(tmp_path):
    rng = np.random.default_rng(1)
    for i, img in enumerate((Image.new("L", (40, 30), 90), Image.new("RGBA", (30, 700), (9, 9, 9, 120)),
                             Image.new("P", (700, 20)), Image.fromarray(rng.integers(0, 65535, (90, 90), np.uint16)),
                             Image.new("RGB", (3, 3)))):
        img.save(tmp_path / f"{i}.png")
        study.overview(tmp_path / f"{i}.png")
        study.close_up(tmp_path / f"{i}.png", [0, 0, 1, 1], "left")


def test_side_by_side_puts_picture_and_model_at_the_same_height(tmp_path):
    pic = tmp_path / "pic.png"
    Image.new("RGB", (400, 800), "red").save(pic)
    shot = io.BytesIO()
    Image.new("RGB", (300, 300), "blue").save(shot, format="PNG")
    out = Image.open(io.BytesIO(study.pair(str(pic), None, shot.getvalue(), "Model (front)")))
    assert out.height == 640 + 28 and out.width == 320 + 12 + 640
    left, right = out.getpixel((100, out.height - 50)), out.getpixel((out.width - 100, out.height - 50))
    assert left[0] > 200 and left[2] < 50 and right[2] > 200 and right[0] < 50


def test_a_crop_of_the_picture_is_shown_enlarged_next_to_the_model(tmp_path):
    pic = tmp_path / "car.png"
    img = Image.new("RGB", (400, 200), "white")
    img.paste((200, 20, 20), (300, 100, 360, 160))      # a red lamp bottom right
    img.save(pic)
    shot = io.BytesIO()
    Image.new("RGB", (320, 240), (230, 230, 230)).save(shot, "PNG")
    png = study.pair(pic, [0.7, 0.45, 0.95, 0.85], shot.getvalue(), "Model")
    out = Image.open(io.BytesIO(png)).convert("RGB")
    assert out.height == 2 * (760 + 28)
    left = np.asarray(out.crop((0, 28, 700, 780)), int)
    assert ((left[..., 0] > 150) & (left[..., 1] < 80)).mean() > .3, "the lamp fills the enlarged crop"


# ---------- the feature list

def feature(**kw):
    return {"name": "intake", "crop": [.1, .5, .3, .7], "shape": "recessed", "depth_mm": 2,
            "evidence": ["occlusion", "cast shadow"], **kw}


def test_features_are_kept_per_picture_and_updated_by_name(tmp_path, monkeypatch):
    monkeypatch.setattr(platforms, "bridge_dir", lambda: tmp_path / "b")
    path, _ = saved(tmp_path)
    assert study.save_features(path, [feature(), feature(name="badge", shape="raised")])["check_again"] == []
    out = study.save_features(path, [{"name": "Intake", "built": True}])
    assert [f["name"] for f in out["features"]] == ["intake", "badge"]
    assert out["features"][0]["built"] and out["features"][0]["shape"] == "recessed"
    assert out["open"] == ["badge"]
    copy = tmp_path / "moved.png"
    copy.write_bytes(open(path, "rb").read())
    assert len(study.load_features(copy)) == 2, "known by its content, not its name"
    other, _ = saved(tmp_path, "o.png", seed=9)
    assert study.load_features(other) == []


def test_raised_or_recessed_needs_two_kinds_of_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(platforms, "bridge_dir", lambda: tmp_path / "b")
    path, _ = saved(tmp_path)
    out = study.save_features(path, [feature(name="a", evidence=["shading"]), feature(name="b"),
                                     feature(name="c", shape="unclear", evidence=[]),
                                     feature(name="d", shape="flat", evidence=[])])
    assert [c.split(":")[0] for c in out["check_again"]] == ["a", "c"]


def test_a_feature_in_an_unreadable_place_is_not_accepted_as_seen(tmp_path, monkeypatch):
    monkeypatch.setattr(platforms, "bridge_dir", lambda: tmp_path / "b")
    Image.new("RGB", (900, 600), (2, 2, 2)).save(tmp_path / "black.png")
    out = study.save_features(tmp_path / "black.png", [feature()])
    assert "shows too little" in out["check_again"][0]


@pytest.mark.parametrize("bad", [{"name": ""}, feature(shape="bumpy"), feature(crop=[.5, 0, .1, 1]),
                                 feature(evidence=["I think so"]), "text"])
def test_wrong_features_say_what_is_wrong(tmp_path, monkeypatch, bad):
    monkeypatch.setattr(platforms, "bridge_dir", lambda: tmp_path / "b")
    path, _ = saved(tmp_path)
    with pytest.raises(ValueError):
        study.save_features(path, [bad])


def test_a_damaged_list_does_not_stop_the_work(tmp_path, monkeypatch):
    monkeypatch.setattr(platforms, "bridge_dir", lambda: tmp_path / "b")
    path, _ = saved(tmp_path)
    study.save_features(path, [feature()])
    next((tmp_path / "b" / "pictures").glob("*.json")).write_text("{", encoding="utf-8")
    assert study.load_features(path) == []


# ---------- the tools

def test_the_tool_answers_with_an_overview_a_close_up_and_the_list(tmp_path, monkeypatch):
    monkeypatch.setattr(platforms, "bridge_dir", lambda: tmp_path / "b")
    path, truth = saved(tmp_path)

    def tool(**kw):
        out = asyncio.run(mcp_server.study_picture(path, **kw))
        return json.loads(out[0]), out[1:]
    report, pictures = tool()
    assert len(pictures) == 1 and "tiles" in report and "light_unproven" in report
    report, pictures = tool(tile="A1", light="top-left")
    assert "circular" in report["light_unproven"], "a light somebody assumed is not a fact"
    assert len(pictures) == 1 and "height guess" in report["panels"]
    badge = next(t for t in truth if t["kind"] == "disc")
    known = {"crop": badge["box"], "shape": "raised" if badge["side"] > 0 else "recessed",
             "what": "badge"}
    report, pictures = tool(tile="A1", known=known)
    assert "light_unproven" not in report
    assert report["light"] in ("left", "top-left", "top") and "height guess" in report["panels"]
    assert tool(known=known)[0]["light"] == report["light"], "also with the overview"
    report, pictures = tool(features=[feature()])
    assert not pictures and report["open"] == ["intake"]
    assert tool()[0]["features"][0]["name"] == "intake"
    for kw in ({"tile": "Q9"}, {"crop": [1, 0, 0, 1]}, {"light": "above"}, {"known": "badge"},
               {"known": {"crop": [0, 0, 1, 1], "shape": "flat", "what": "badge"}},
               {"known": {"crop": [0, 0, .3, .3], "shape": "raised"}}, {"features": [{}]}):
        with pytest.raises(mcp_server.ToolError):
            tool(**kw)
    with pytest.raises(mcp_server.ToolError):
        asyncio.run(mcp_server.study_picture(str(tmp_path / "none.png")))


def test_the_comparison_shows_both_sides_in_the_detail_view_and_lists_what_is_open(tmp_path, monkeypatch):
    import base64

    monkeypatch.setattr(platforms, "bridge_dir", lambda: tmp_path / "b")
    path, _ = saved(tmp_path, mode="shadow")
    study.save_features(path, [feature(), feature(name="badge", crop=[.8, .8, .9, .9], shape="raised")])
    asked = []

    async def raw(op, args, **_):
        asked.append(args)
        if not args.get("screenshot"):
            return {}
        shot = io.BytesIO()
        relief.plate(size=(args["width"], args["height"]))[0].save(shot, "PNG")
        return {"camera": "c", "image_png_base64": base64.b64encode(shot.getvalue()).decode()}
    monkeypatch.setattr(mcp_server, "_raw", raw)
    out = asyncio.run(mcp_server.compare_to_picture(path, ["front"], crop=[.05, .4, .4, .8]))
    meta = json.loads(out[0])
    assert [f["name"] for f in meta["features"]] == ["intake"], "only those in the crop"
    img = Image.open(io.BytesIO(out[1].data))
    assert img.height > 1000 and max(img.size) <= 2576, "photo and model, with the detail view below"
    out = asyncio.run(mcp_server.compare_to_picture(path, ["front", "left"]))
    assert [f["name"] for f in json.loads(out[0])["features"]] == ["intake", "badge"]
    assert Image.open(io.BytesIO(out[1].data)).height == 640 + 28
