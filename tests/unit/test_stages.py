"""Stages of a headless script (`# %% name`): an unchanged beginning is not computed again."""

import json
import os
import subprocess
import sys
import time

import pytest

from freecad_bridge import headless, stages


@pytest.fixture
def run(tmp_path):
    """Runs a script the way the wrapper does, in a process of its own; returns result, stages and output."""
    def go(script, ok=True, min_s=0):
        src = tmp_path / "script.py"
        src.write_text(script, encoding="utf-8")
        code = ("import sys, importlib.util as u\n"
                f"s = u.spec_from_file_location('fcb_stages', {stages.__file__!r}); m = u.module_from_spec(s)\n"
                "sys.modules['fcb_stages'] = m; s.loader.exec_module(m)\n"
                f"m.SAVE_AFTER_S = {min_s}\n"
                "import json, traceback\n"
                f"ns = {{'WORKDIR': {str(tmp_path / 'work')!r}, '_result': None}}\n"
                "try:\n"
                f"    m.run(open({str(src)!r}, encoding='utf-8').read(), ns, {str(tmp_path / 'store')!r})\n"
                "    print('FCB_STATUS=ok')\n"
                "except Exception:\n"
                "    traceback.print_exc(); print('FCB_STATUS=error')\n"
                "print('FCB_RESULT=' + json.dumps(ns['_result'], default=repr))\n")
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"}, encoding="utf-8")
        out = headless.parse_output(p.stdout + p.stderr)
        assert (out["status"] == "ok") is ok, out["output"]
        out["states"] = [s["state"] for s in out["stages"]]
        return out
    return go


THREE = """import math
W = 3
class Box:
    def __init__(self, v): self.v = v
def grow(x, by=W):
    return x + by * W
# %% shell
print("building shell")
box = Box([1, 2]); same = box.v
half = lambda x: x / 2
# %% seams
same.append(grow(5))
W = 4
# %% check
_result = [box.v, grow(5), half(3), math.floor(2.5), box.__class__ is Box]
"""


def test_the_second_run_starts_after_the_last_unchanged_stage(run):
    first = run(THREE)
    assert first["result"] == [[1, 2, 14], 17, 1.5, 2, True]           # `by` keeps the 3 from when it was defined
    assert [s["name"] for s in first["stages"]] == ["start", "shell", "seams", "check"]
    assert first["states"] == ["built"] * 4
    changed = run(THREE.replace("_result = [", "_result = ['new', "))
    assert changed["result"] == ["new", [1, 2, 14], 17, 1.5, 2, True]
    assert changed["states"] == ["reused", "reused", "reused", "built"]
    assert "building shell" not in changed["output"]
    early = run(THREE.replace("[1, 2]", "[1, 3]"))
    assert early["result"][0] == [1, 3, 14] and early["states"] == ["reused", "built", "built", "built"]


def test_a_failure_keeps_what_was_built(run):
    broken = run(THREE.replace("W = 4", "W = 4 / 0"), ok=False)
    assert broken["states"] == ["built", "built", "failed"] and "line 13" in broken["output"]
    fixed = run(THREE)
    assert fixed["states"] == ["reused", "reused", "built", "built"] and fixed["result"][0] == [1, 2, 14]


def test_comments_do_not_count_as_a_change(run):
    run(THREE)
    assert run(THREE.replace("W = 3\n", "W = 3   # wall\n\n# note\n"))["states"][:3] == ["reused"] * 3


def test_a_changed_helper_file_or_input_is_noticed(run, tmp_path):
    (tmp_path / "parts_lib.py").write_text("SIZE = 5\n")
    (tmp_path / "in.txt").write_text("a")
    script = (f"import sys\nsys.path.insert(0, {str(tmp_path)!r})\n# %% one\nimport parts_lib\n"
              f"x = parts_lib.SIZE\n# %% two\nt = open({str(tmp_path / 'in.txt')!r}).read()\n"
              "# %% three\n_result = [x, t]\n")
    assert run(script)["result"] == [5, "a"]
    assert run(script)["states"] == ["reused"] * 4
    (tmp_path / "in.txt").write_text("bcd")
    again = run(script)
    assert again["result"] == [5, "bcd"] and again["states"] == ["reused", "reused", "built", "built"]
    (tmp_path / "parts_lib.py").write_text("SIZE = 777\n")
    again = run(script)
    assert again["result"] == [777, "bcd"] and again["states"] == ["reused", "built", "built", "built"]


def test_a_file_that_appears_later_is_noticed(run, tmp_path):
    late = tmp_path / "late.txt"
    script = (f"import os\nfrom os.path import isfile\n# %% look\np = {str(tmp_path)!r} + '/late' + '.txt'\n"
              "t = open(p).read() if os.path.exists(p) and isfile(p) else 'none'\n# %% end\n_result = t\n")
    assert run(script)["result"] == "none"
    assert run(script)["states"] == ["reused"] * 3
    late.write_text("here")
    again = run(script)
    assert again["result"] == "here" and again["states"] == ["reused", "built", "built"]
    path = run("from pathlib import Path\n# %% a\nx = Path('/nowhere').exists()\n# %% b\n_result = x\n")
    assert "exists" in path["stages"][1]["not_saved"]


def test_what_cannot_be_saved_is_built_again_and_named(run):
    gen = run("# %% a\ng = (i for i in range(3))\n# %% b\n_result = next(g)\n")
    assert gen["result"] == 0 and "g" in gen["stages"][0]["not_saved"]
    assert run("# %% a\ng = (i for i in range(3))\n# %% b\n_result = next(g)\n")["states"] == ["built", "built"]
    work = run("# %% a\np = WORKDIR + '/x'\n# %% b\n_result = p\n")
    assert "WORKDIR" in work["stages"][0]["not_saved"]
    patched = run("import math\n# %% a\nmath.tau = 1\n# %% b\n_result = math.tau\n")
    assert "math.tau" in patched["stages"][1]["not_saved"]


def test_quick_stages_are_not_written(run, tmp_path):
    out = run(THREE, min_s=60)
    assert out["states"] == ["built"] * 4 and not any((tmp_path / "store").glob("*/state.pkl"))


def test_a_script_file_run_with_exec_has_its_stages_too(run, tmp_path):
    build = tmp_path / "build.py"
    build.write_text(THREE, encoding="utf-8")
    script = f"exec(open({str(build)!r}).read())"
    assert stages.has_stages(script) and not stages.has_stages("x = 1\n")
    assert not stages.has_stages("s = '''\n# %% a\n'''"), "a mark inside a text is no stage"
    assert run(script)["states"] == ["built"] * 4
    out = run(script + "\n_result.append('more')")
    assert out["states"] == ["reused"] * 3 + ["built"] and out["result"][-1] == "more"


def test_a_damaged_state_is_built_again(run, tmp_path):
    run(THREE)
    for f in (tmp_path / "store").glob("*/state.pkl"):
        f.write_bytes(b"broken")
    assert run(THREE)["result"] == [[1, 2, 14], 17, 1.5, 2, True]


def test_the_store_stays_small(tmp_path):
    for i in range(5):
        d = tmp_path / f"s{i}"
        d.mkdir()
        (d / "state.pkl").write_bytes(b"x" * 1000)
        os.utime(d, (time.time() - 100 + i,) * 2)
    stages.prune(str(tmp_path), max_bytes=2500)
    assert sorted(os.listdir(tmp_path)) == ["s3", "s4"]


def test_progress_lines_are_read_from_the_output():
    out = headless.parse_output('hello\nFCB_STAGE=' + json.dumps({"name": "shell", "state": "built", "s": 2.5})
                                + "\nFCB_STATUS=ok\nFCB_RESULT=1\n")
    assert out["stages"] == [{"name": "shell", "state": "built", "s": 2.5}] and out["output"] == "hello"
