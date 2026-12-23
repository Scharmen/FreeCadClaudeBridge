"""What the chat shows under an answer: before/after pictures, the model's files, the quick print check."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin" / "addon" / "ClaudeBridge"))

from claudebridge.bridge import projects  # noqa: E402
from claudebridge.panel import look  # noqa: E402


def picture(w, h, spot=None):
    """BGRA bytes: grey, with a white rectangle (x0, y0, x1, y1)."""
    out = bytearray(b"\x80\x80\x80\xff" * (w * h))
    if spot:
        for y in range(spot[1], spot[3]):
            for x in range(spot[0], spot[2]):
                out[(y * w + x) * 4:(y * w + x) * 4 + 4] = b"\xff\xff\xff\xff"
    return bytes(out)


def test_only_the_changed_place_is_marked():
    cells = look.changed_cells(picture(40, 30), picture(40, 30, (10, 10, 12, 12)), 40, 30)
    assert cells == {(10, 10), (11, 10), (10, 11), (11, 11)}
    assert look.changed_cells(picture(40, 30), picture(40, 30), 40, 30) == set()
    noise = bytearray(picture(40, 30))
    noise[0] += 9                                    # a little anti-aliasing noise is no change
    assert look.changed_cells(picture(40, 30), bytes(noise), 40, 30) == set()


def test_the_outline_runs_around_a_place_not_through_it():
    lines = look.outline({(5, 5), (6, 5)}, grow=0)
    assert len(lines) == 6                           # around two cells side by side, no line between them
    assert (6, 5, 6, 6) not in lines
    assert len(look.outline({(5, 5)}, grow=1)) == 12


def test_the_models_files_newest_first(tmp_path):
    for i, name in enumerate(["Car.FCStd", "exports/car.3mf", "print/Whole/car_v2.3mf", "references/audi.jpg",
                              "Car.20261223.FCBak", "build.py", ".hidden/x.stl", "print/vorschau/p1.png"]):
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
        os.utime(p, (1000 + i, 1000 + i))
    found = projects.files(str(tmp_path))
    assert [os.path.relpath(f, tmp_path).replace(os.sep, "/") for f in found] == [
        "references/audi.jpg", "print/Whole/car_v2.3mf", "exports/car.3mf", "Car.FCStd"]
    assert len(projects.files(str(tmp_path), limit=2)) == 2
    assert projects.files(str(tmp_path / "nowhere")) == []


def test_an_export_never_overwrites_an_older_one(tmp_path):
    first = projects.free_name(str(tmp_path), "Car: v1", ".3mf")
    assert os.path.basename(first) == "Car_ v1.3mf"
    Path(first).write_text("x")
    assert os.path.basename(projects.free_name(str(tmp_path), "Car: v1", ".3mf")) == "Car_ v1 (2).3mf"


def test_the_print_check_in_words():
    t = look.theme()
    good = look.check_table({"ok": True, "prints": [{"objects": ["Cube"], "ok": True, "problems": [],
                                                     "warnings": []}]}, t)
    assert "Ready to print" in good
    bad = look.check_table({"ok": False, "prints": [{"objects": ["Lid"], "ok": False, "problems": [
        {"cause": "wall <0.4 mm", "fix": "make it 0.8 mm"}], "warnings": [{"cause": "needs support"}]}]}, t)
    assert "wall &lt;0.4 mm" in bad and "make it 0.8 mm" in bad and "needs support" in bad and "Ready" not in bad
