"""Against a real FreeCAD 1.1 without GUI (CI: Linux AppImage, Windows portable; locally any install).

Set FREECAD_TARGET to a FreeCAD.app, install folder, freecadcmd, AppImage or extracted AppImage.
Answers the platform questions of the plan (bundled Python, freecadcmd, user directory, invocation)
and writes them to the GitHub job summary.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import anyio
import pytest

from freecad_bridge import headless, installer, platforms

TARGET = os.environ.get("FREECAD_TARGET")
pytestmark = pytest.mark.skipif(not TARGET, reason="FREECAD_TARGET not set")
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def install():
    found = installer.discover(TARGET)
    assert found, f"no FreeCAD found at {TARGET}"
    return found[0]


@pytest.fixture
def bridge(tmp_path, monkeypatch):
    monkeypatch.setenv("FREECAD_BRIDGE_DIR", str(tmp_path / "bridge"))
    return tmp_path


def summary(lines):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


def run_cmd(install, code, tmp_path):
    script = tmp_path / "probe_extra.py"
    script.write_text(code, encoding="utf-8")
    proc = subprocess.run([*install.command, str(script)], capture_output=True, text=True, timeout=300,
                          env=platforms.clean_env(), stdin=subprocess.DEVNULL)
    return proc.stdout + proc.stderr


def test_probe_reports_platform_facts(install, tmp_path):
    assert install.version.startswith("1.1")
    out = run_cmd(install, "import sys, FreeCAD as App\nprint('FCB_PY=' + sys.version.split()[0])\n"
                           "print('FCB_HOME=' + App.getHomePath())\n", tmp_path)
    facts = installer.parse_probe(out)
    summary([f"### FreeCAD on {sys.platform}", "",
             f"- version: {install.version}", f"- command: `{install.freecadcmd}`",
             f"- user directory: `{install.user_app_data}`", f"- bundled Python: {facts.get('py')}",
             f"- home: `{facts.get('home')}`"])
    assert facts.get("py", "").startswith("3.")


def test_addon_installs_and_imports_in_freecad_python(install, bridge, tmp_path, monkeypatch):
    monkeypatch.setattr(installer, "discover", lambda explicit=None: [install])
    assert installer.install(str(ROOT / "plugin/addon/ClaudeBridge"), out=print) == 0
    assert (install.user_app_data / "Mod" / "ClaudeBridge" / "InitGui.py").is_file()
    code = ("import json, sys\n"
            "import claudebridge, claudebridge.bridge.protocol as p, claudebridge.bridge.journal as j\n"
            "import claudebridge.bridge.childenv, claudebridge.bridge.serialize, claudebridge.panel.stream as s\n"
            "jr = j.Journal(); jr.add('created', doc='D', object='A')\n"
            "print('FCB_RESULT=' + json.dumps({'version': claudebridge.__version__, 'proto': p.PROTOCOL_VERSION,"
            " 'events': len(jr.since()['events']), 'args': s.build_args('x')[:2]}))\n")
    out = run_cmd(install, code, tmp_path)
    line = next((ln for ln in out.splitlines() if ln.startswith("FCB_RESULT=")), None)
    assert line, out[-2000:]
    data = json.loads(line.split("=", 1)[1])
    assert data["events"] == 1 and data["args"] == ["-p", "x"]


def test_run_headless_with_real_freecadcmd(install, bridge):
    platforms.update_config(freecadcmd_cmd=install.command, freecadcmd=install.freecadcmd)
    out = anyio.run(headless.run_headless,
                    "import Part, os\nb = Part.makeBox(10, 20, 30)\nb.exportStep(os.path.join(WORKDIR, 'b.step'))\n"
                    "print('done')\n_result = {'volume': b.Volume}", 300)
    assert out["ok"], out
    assert out["result"] == {"volume": 6000.0} and "done" in out["output"]
    assert (Path(out["workdir"]) / "b.step").stat().st_size > 1000


STAGED = """import FreeCAD as App, Part, Mesh, MeshPart, math
from FreeCAD import Vector
R = 6
class Guard:
    def __init__(self, s): self.s = s
    def cut(self, t): self.s = self.s.cut(t); return self
def hole(x, r=R / 4): return Part.makeCylinder(r, 40, Vector(x, 5, -5))
# %% body
print("building body")
box = Part.makeBox(30, 10, 20)
box.Placement = App.Placement(Vector(1, 2, 3), App.Rotation(Vector(0, 0, 1), 30))
flat = Part.makeBox(30, 10, 20)
edge = flat.Edges[0]
g = Guard(flat)
parts = {'a': box, 'holes': [hole(5), hole(12)], 'none': Part.Shape()}
curve = Part.BSplineCurve(); curve.interpolate([Vector(0, 0, 0), Vector(5, 3, 0), Vector(9, 0, 2)])
line = Part.LineSegment(Vector(), Vector(1, 2, 3))
mesh = MeshPart.meshFromShape(Shape=flat, LinearDeflection=0.1)
pl, rot, mat, bb = box.Placement, App.Rotation(10, 20, 30), box.Placement.toMatrix(), box.BoundBox
# %% cuts
for h in parts['holes']: g.cut(h)
rounded = flat.makeFillet(1, [edge])
# %% report
def r(v): return round(v, 6)
_result = {'box': r(box.Volume), 'g': r(g.s.Volume), 'valid': g.s.isValid(), 'rounded': r(rounded.Volume),
           'mine': any(e.isSame(edge) for e in flat.Edges), 'place': [r(v) for v in box.Placement.Base],
           'poles': [[r(c) for c in p] for p in curve.getPoles()], 'line': r(line.length()),
           'facets': mesh.CountFacets, 'mesh': r(mesh.Volume), 'null': parts['none'].isNull(),
           'pl': [r(v) for v in pl.Rotation.Q], 'rot': [r(v) for v in rot.Q], 'mat': [r(v) for v in mat.A],
           'bb': r(bb.DiagonalLength), 'cylinder': type(parts['holes'][0].Faces[0].Surface).__name__}
"""


def test_stages_keep_real_shapes(install, bridge, monkeypatch):
    """A state read back gives the same numbers as a build in one go; only the changed stage runs."""
    platforms.update_config(freecadcmd_cmd=install.command, freecadcmd=install.freecadcmd)
    whole = anyio.run(headless.run_headless, STAGED.replace("# %%", "#"), 300)
    assert whole["ok"] and "stages" not in whole, whole
    save_all = "import sys\nsys.modules['fcb_stages'].SAVE_AFTER_S = 0\n"

    def run(script):
        out = anyio.run(headless.run_headless, save_all + script, 300)
        return out, [s["state"] for s in out["stages"]]

    first, states = run(STAGED)
    assert first["ok"] and states == ["built"] * 4, first
    assert not any("not_saved" in s for s in first["stages"]), first["stages"]
    broken, states = run(STAGED.replace("def r(v)", "1 / 0\ndef r(v)"))
    assert not broken["ok"] and states == ["reused"] * 3 + ["failed"], broken
    again, states = run(STAGED.replace("def r(v)", "fixed = 1\ndef r(v)"))
    assert states == ["reused"] * 3 + ["built"] and "building body" not in again["output"]
    assert again["result"] == first["result"] == whole["result"]
    middle, states = run(STAGED.replace("g.cut(h)", "g.cut(h).cut(hole(20))"))
    assert states == ["reused", "reused", "built", "built"] and middle["result"]["g"] < first["result"]["g"]


def test_an_open_document_is_not_kept_in_a_state(install, bridge):
    platforms.update_config(freecadcmd_cmd=install.command, freecadcmd=install.freecadcmd)
    out = anyio.run(headless.run_headless, "import sys\nsys.modules['fcb_stages'].SAVE_AFTER_S = 0\n"
                    "import FreeCAD as App\n# %% doc\nd = App.newDocument('X')\n# %% end\n_result = d.Name\n", 300)
    assert out["ok"] and out["result"] == "X" and "document" in out["stages"][1]["not_saved"]


def test_a_shape_file_under_a_computed_name_is_watched(install, bridge):
    """Claude's car build reads its lettering with Part.read(OUT + k + '.brep'): C++ reads it, unseen by Python."""
    platforms.update_config(freecadcmd_cmd=install.command, freecadcmd=install.freecadcmd)

    def run(script):
        out = anyio.run(headless.run_headless, "import sys\nsys.modules['fcb_stages'].SAVE_AFTER_S = 0\n" + script, 300)
        assert out["ok"], out
        return out

    def box(size):
        run(f"import Part\n# %% a\nPart.makeBox({size}, 1, 1).exportBrep({str(bridge)!r} + '/b.brep')\n")

    script = (f"import Part\nOUT = {str(bridge)!r}\ndef get(k): return Part.read(OUT + '/' + k + '.brep')\n"
              "# %% read\ns = get('b')\n# %% end\n_result = s.Volume\n")
    box(2)
    assert round(run(script)["result"], 6) == 2
    assert [s["state"] for s in run(script)["stages"]] == ["reused"] * 3
    box(35)
    changed = run(script)
    assert round(changed["result"], 6) == 35 and [s["state"] for s in changed["stages"]] == ["reused", "built", "built"]
