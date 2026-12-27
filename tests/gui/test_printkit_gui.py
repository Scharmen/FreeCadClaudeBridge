# ruff: noqa: E501
"""The print export inside FreeCAD: the button, what it reads from the document, the PDF guide."""

import json
import re
from pathlib import Path

import pytest

from freecad_bridge import client

pytestmark = pytest.mark.skipif(not client.list_instances(), reason="no running FreeCAD with ClaudeBridge")
DOC = "BridgeITestPrint"
MODEL = """
V = App.Vector
def add(name, shape, color):
    o = doc.addObject("Part::Feature", name)
    o.Shape = shape
    o.ViewObject.ShapeColor = color
    return o
add("Body", Part.makeBox(100, 40, 25, V(0, -20, 10)), (0.04, 0.35, 0.17))
add("Roof", Part.makeBox(50, 30, 15, V(25, -15, 35)), (0, 0, 0))
add("Hidden", Part.makeBox(5, 5, 5), (1, 0, 0)).ViewObject.Visibility = False
for name, x, y0 in (("FL", 20, 20.5), ("RL", 80, 20.5), ("FR", 20, -30.5), ("RR", 80, -30.5)):
    y = V(0, 1, 0)
    add("Tyre_" + name, Part.makeCylinder(12, 10, V(x, y0, 12), y).cut(Part.makeCylinder(8, 10, V(x, y0, 12), y)), (0.08, 0.08, 0.08))
    add("Rim_" + name, Part.makeCylinder(8, 10, V(x, y0, 12), y), (0.7, 0.7, 0.72))
doc.recompute()
"""


def call(op, timeout_s=120, **args):
    return client.call(op, args, timeout_s=timeout_s).result


def py(code, timeout_s=300):
    return call("run_python", code=code, doc=DOC, timeout_s=timeout_s, timeout_s_=None) if False else client.call(
        "run_python", {"code": code, "doc": DOC, "timeout_s": timeout_s}, timeout_s=timeout_s + 10).result["result"]


@pytest.fixture(autouse=True)
def fresh():
    for d in call("status").get("documents", []):
        if d["name"].startswith(DOC):
            call("document", action="close", name=d["name"], force=True)
    call("document", action="new", name=DOC)
    client.call("run_python", {"code": MODEL, "doc": DOC})
    yield
    for d in call("status").get("documents", []):
        if d["name"].startswith(DOC):
            call("document", action="close", name=d["name"], force=True)


def test_the_button_exists_as_a_command():
    assert py("import FreeCADGui as G\n_result = 'ClaudeBridge_PrintExport' in G.listCommands()") is True


def test_only_what_is_visible_is_offered_with_its_colour():
    r = py("from claudebridge.printkit import dialog\nitems = dialog.collect(doc)\n_result = "
           "{o['name']: o['color'] for o in items}")
    assert "Hidden" not in r and "Body" in r and r["Roof"] == "#000000" and re.fullmatch(r"#[0-9a-f]{6}", r["Body"])


def test_the_wheels_are_suggested_as_moving():
    r = py("from claudebridge.printkit import dialog, plan\n_result = plan.detect_moving(dialog.collect(doc))")
    assert len(r) == 4 and all(m["axis"] == "y" and m["checked"] for m in r)


def test_the_dialog_asks_for_printer_and_assembly_and_opens_nothing_by_itself():
    r = py("""
from claudebridge.printkit import dialog
d = dialog.PrintDialog(doc)
opts = d.options()
d.deleteLater()
_result = {"printer": opts["printer"]["name"], "join": opts["join"], "moving": len(opts["moving"]),
           "whole": opts["whole"], "split": opts["split"], "visible": d.isVisible()}
""")
    assert r["printer"] and r["join"] in ("pins", "glue") and r["moving"] == 4 and r["whole"]
    assert r["visible"] is False


def test_export_creates_files_and_a_guide(tmp_path):
    folder = str(tmp_path / "kit")
    r = py(f"""
from claudebridge.printkit import dialog
d = dialog.PrintDialog(doc)
opts = d.options()
opts["split"] = True
d.deleteLater()
_result = dialog.export_now(doc, opts, {folder!r})
""", timeout_s=280)
    assert r["ok"], r
    pdf = Path(r["guide"])
    data = pdf.read_bytes()
    assert data[:4] == b"%PDF" and len(data) > 5000
    assert len(re.findall(rb"/Type\s*/Page[^s]", data)) >= 4, "cover, parts, at least one step and tips"
    report = json.loads((Path(folder) / "report.json").read_text())
    assert report["whole"]["fits"] and report["axles"]["count"] == 4
    assert (Path(folder) / report["whole"]["file"]).is_file()


def test_one_print_needs_no_split_and_still_gets_a_guide(tmp_path):
    folder = tmp_path / "kit"
    r = py(f"""
from claudebridge.printkit import dialog
d = dialog.PrintDialog(doc)
opts = d.options()
opts["split"] = False
d.deleteLater()
_result = dialog.export_now(doc, opts, {str(folder)!r})
""", timeout_s=280)
    assert r["ok"], r
    assert r["pieces"] == 5, "one print and four wheels"
    assert Path(r["guide"]).read_bytes()[:4] == b"%PDF"
    report = json.loads((folder / "report.json").read_text())
    assert report["pieces"] == [] and report["joints"] == []
    assert (folder / report["together"]["file"]).is_file()


def test_the_dialog_splits_by_default_when_one_print_cannot_work_or_changes_colour_all_the_time():
    r = py("""
from claudebridge.printkit import dialog
d = dialog.PrintDialog(doc)
d.printer.setCurrentText("Bambu Lab P1S / X1C")
wheels = d.split.isChecked()
d.deleteLater()
for o in doc.Objects:
    if o.Name.startswith(("Tyre", "Rim")):
        o.ViewObject.Visibility = False
d = dialog.PrintDialog(doc)
d.printer.setCurrentText("Bambu Lab P1S / X1C")
many = d.split.isChecked()
d.printer.setCurrentText("Creality Ender 3")
one = d.split.isChecked()
d.deleteLater()
_result = [wheels, many, one]
""")
    assert r == [True, False, True], "wheels in two colours, a roof on a body, one colour at a time"


def test_the_guide_is_written_in_both_languages(tmp_path):
    r = py(f"""
import json
from claudebridge.printkit import dialog, guide
d = dialog.PrintDialog(doc)
opts = d.options()
opts["split"] = True
d.deleteLater()
out = dialog.export_now(doc, opts, {str(tmp_path / 'kit')!r})
report = json.load(open({str(tmp_path / 'kit' / 'report.json')!r}))
report["lang"] = "en"
_result = guide.build(report, {str(tmp_path / 'kit')!r}, {str(tmp_path / 'en.pdf')!r})
""", timeout_s=280)
    assert Path(r).read_bytes()[:4] == b"%PDF"


def test_a_step_shows_its_part_from_a_side_where_it_can_be_seen(tmp_path):
    r = py(f"""
import json, os
from claudebridge.printkit import guide
def box(name, x0, y0, z0, x1, y1, z1, color):
    s = Part.makeBox(x1 - x0, y1 - y0, z1 - z0, App.Vector(x0, y0, z0))
    verts, tris = s.tessellate(0.1)
    json.dump({{"verts": [list(v) for v in verts], "tris": tris, "color": color}}, open(os.path.join({str(tmp_path)!r}, name), "w"))
    return {{"id": name, "preview": name}}
pieces = [box("body", 0, 0, 0, 100, 40, 30, "#0a5a2b"), box("lamp", -2, 10, 10, 0, 20, 20, "#ffffff"),
          box("exhaust", 100, 10, 5, 104, 20, 12, "#c8141a")]
views = guide.Views({str(tmp_path)!r}, pieces)
out = {{}}
for p in ("lamp", "exhaust"):
    seen, whole = views.best({{"body", p}}, {{p}}).visible({{"body", p}}, {{p}})
    out[p] = seen / whole
first = views.first.visible({{"body", "exhaust"}}, {{"exhaust"}})
_result = {{"share": out, "first": first[0], "lamp_uses_first": views.best({{"body", "lamp"}}, {{"lamp"}}) is views.first}}
""")
    assert r["share"]["lamp"] > 0.5 and r["share"]["exhaust"] > 0.5
    assert r["first"] == 0 and r["lamp_uses_first"] is True, "the usual side stays when the part shows there"


def test_the_button_is_in_the_menu_and_toolbar_of_a_normal_workbench():
    r = py("""
import FreeCADGui as G
from PySide import QtGui, QtWidgets
Action = getattr(QtGui, "QAction", None) or QtWidgets.QAction
G.activateWorkbench("PartWorkbench")
G.updateGui()
w = G.getMainWindow()
actions = [a for a in w.findChildren(Action) if a.text().startswith("3D print export")]
bars = [b.objectName() for b in w.findChildren(QtWidgets.QToolBar)
        if any(a.text().startswith("3D print export") for a in b.actions())]
_result = {"actions": len(actions), "bars": bars}
""")
    assert r["actions"] >= 1 and r["bars"], r


def test_the_create_button_runs_the_export_in_the_background(tmp_path):
    folder = str(tmp_path / "kit")
    r = py(f"""
from claudebridge.printkit import dialog
d = dialog.PrintDialog(doc)
d.folder.setText({folder!r})
d.start()
started = d.bar.isVisible() or not d.start_btn.isEnabled()
assert d.proc.waitForFinished(240000)
d._finished()
_result = {{"started": started, "state": d.state.text(), "open": not d.open_btn.isHidden()}}
d.deleteLater()
""".replace("{folder!r}", repr(folder)).replace("{{{{", "{{").replace("}}}}", "}}"), timeout_s=280)
    assert r["started"] and r["open"], r
    assert any(Path(folder).glob("*.pdf"))


def test_a_picture_of_the_dialog(tmp_path):
    r = py(f"""
from claudebridge.printkit import dialog
d = dialog.PrintDialog(doc)
d.show()
d.adjustSize()
FreeCADGui_ = __import__("FreeCADGui")
FreeCADGui_.updateGui()
ok = d.grab().save({str(tmp_path / 'dialog.png')!r})
d.close()
d.deleteLater()
_result = ok
""")
    assert r is True


def test_print_export_is_a_bridge_operation_for_claude(tmp_path):
    folder = str(tmp_path / "print")
    r = call("print_export", timeout_s=400, doc=DOC, printer="kobra s1", mode="split", folder=folder)
    assert r["printer"] == "Anycubic Kobra S1" and r["folder"] == folder
    files = r["files"]
    assert any(f.endswith(".3mf") for f in files) and any(f.endswith(".pdf") for f in files), files
    assert all((Path(folder) / f).is_file() for f in files)
    assert r["prints"] >= 2 and r["moving"], "the wheels turn; the split gives several prints"
    assert len(json.dumps(r)) < 3000, "a compact answer, not the whole report"


def test_the_kit_plan_answers_with_numbers_and_writes_nothing():
    r = call("print_export", timeout_s=400, doc=DOC, printer="kobra s1", mode="plan")
    assert r["mode"] == "plan" and r["prints"] >= 1 and "folder" not in r and "files" not in r
    assert isinstance(r["joints"], dict) and isinstance(r["glue"], list) and r["print_list"]
    assert len(json.dumps(r)) < 3000


def test_freecad_stays_free_while_claude_makes_the_print_files(tmp_path):
    """The user reported a chat that could not be clicked: FreeCAD waited minutes for the export."""
    import threading
    import time

    got = []
    t = threading.Thread(target=lambda: got.append(call("print_export", timeout_s=400, doc=DOC, mode="split",
                                                        folder=str(tmp_path / "kit"))))
    t.start()
    try:
        running = "from claudebridge.addon import _state\n_result = [j.op for j in _state['executor'].later]"
        end = time.monotonic() + 20
        while py(running) != ["print_export"]:
            assert time.monotonic() < end
            time.sleep(0.05)
        assert call("status")["busy"] is False
        with pytest.raises(client.BridgeError, match="still running"):
            call("print_export", doc=DOC, mode="plan")
        assert not got
        strip = """
from claudebridge.panel import dock
p = dock.ensure_panel(); p._show_export()
_result = [not p.export_bar.isHidden(), p.export_title.text(), p.export_step.text(), p.export_end.text()]
"""
        shown = py(strip)
        assert shown[0] and "3D print export" in shown[1] and shown[2] and shown[3] == "Cancel"
    finally:
        t.join(300)
    assert got[0]["prints"] and got[0]["guide"] and py(running) == []
    shown = py(strip)
    assert "Finished" in shown[2] and "parts" in shown[2] and shown[3] == "Close"
    assert py("p = dock.ensure_panel(); p.export_end.click(); _result = p.export_bar.isHidden()")


def test_cancel_in_the_chat_ends_claudes_export_and_claude_hears_why(tmp_path):
    import threading
    import time

    got = []

    def export():
        try:
            call("print_export", timeout_s=300, doc=DOC, mode="split", folder=str(tmp_path / "kit"))
        except client.BridgeError as e:
            got.append(str(e))

    t = threading.Thread(target=export)
    t.start()
    end = time.monotonic() + 20
    while not py("from claudebridge.printkit import running\n_result = len(running.active())"):
        assert time.monotonic() < end
        time.sleep(0.05)
    py("from claudebridge.panel import dock\np = dock.ensure_panel(); p._show_export(); p.export_end.click()")
    t.join(20)
    assert got and "cancelled the export" in got[0]
    assert "Stopped" in py("p._show_export(); _result = p.export_step.text()")
    py("p.export_end.click()")


def test_an_export_nobody_waits_for_is_stopped(tmp_path):
    """Stop in the chat ends the job too; it would go on for minutes with all processor cores."""
    import subprocess
    import sys
    import time

    waiter = subprocess.Popen([sys.executable, "-c", "from freecad_bridge import client\nclient.call('print_export', "
                               f"{{'doc': {DOC!r}, 'mode': 'split', 'folder': {str(tmp_path / 'kit')!r}}}, timeout_s=300)"])
    pids = "from claudebridge.addon import _state\n_result = [j.proc.pid for j in _state['executor'].later]"
    end = time.monotonic() + 20
    while not py(pids):
        assert time.monotonic() < end
        time.sleep(0.05)
    waiter.kill()
    waiter.wait()
    end = time.monotonic() + 10
    while py(pids):
        assert time.monotonic() < end, "the export still runs"
        time.sleep(0.2)
    assert not (tmp_path / "kit" / "Assembly_guide.pdf").exists()


def test_print_export_names_the_printers_it_knows():
    with pytest.raises(client.BridgeError) as e:
        call("print_export", doc=DOC, printer="Nonexistent 9000")
    assert "Anycubic Kobra S1" in e.value.message


def test_the_export_window_shows_only_what_matters_for_the_choice():
    r = py("""
from claudebridge.printkit import dialog, plan
d = dialog.PrintDialog(doc)
d.printer.setCurrentIndex(0); d.split.setChecked(True)
def state(): return [d.own_rows[0].isHidden(), d.join_row.isHidden(), d.more.isHidden(), d.start_btn.isEnabled()]
out = [state(), d.specs.text()]
d.printer.setCurrentIndex(d.printer.count() - 1); d.split.setChecked(False); d.details.setChecked(True)
out.append(state())
d.whole.setChecked(False)
out += [state()[3], d.state.text()]
d.whole.setChecked(True); d.moving_boxes[0].setChecked(False)
out += [state()[3], d.moving_boxes[0].text()[0], len(d.options()["moving"]) if "moving" in d.options() else None, d.isModal()]
d.deleteLater()
_result = out
""")
    assert r[0] == [True, False, True, True]
    assert "250" in r[1] and r[2] == [False, True, False, True]
    assert r[3] is False and r[4] and r[5] is True and r[6] == "+" and r[8] is False
