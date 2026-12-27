"""No slicer program is looked for, read or started: not by the bridge, and not by code or commands of Claude."""

import ast
import json
import re
from pathlib import Path

import pytest

from claudebridge.bridge import slicers
from claudebridge.panel import prompts, stream

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("code", [
    "import subprocess\nsubprocess.run(['/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer', '--slice', '0'])",
    "import os\nprint([a for a in os.listdir('/Applications') if 'BambuStudio' in a])",
    "open('/Users/x/Library/Application Support/AnycubicSlicerNext/AnycubicSlicerNext.conf').read()",
    "import os; os.system('prusa-slicer --export-gcode a.stl')",
    "QtCore.QProcess.startDetached('UltiMaker Cura', [path])",
])
def test_code_that_reaches_for_a_slicer_is_refused(code):
    why = slicers.refused(code)
    assert "print_export" in why and "slice_check" in why


@pytest.mark.parametrize("code", [
    "for n in ('MirrorCap_L', 'MirrorCap_R'):\n    open(n)",                  # "orCa" inside a name
    "import os\nwires = shape.slice(V(0, 0, 1), 3)\nos.path.join('a', 'b')",
    "obj.Label = 'Open the 3MF in OrcaSlicer'",                                 # only text
    "# OrcaSlicer reads this\nopen('part.stl')",
    "accurate = obscura = 1\nopen('x')",
])
def test_ordinary_code_passes(code):
    assert slicers.refused(code) == ""


def _denied(command):
    rules = [r[5:-1] for r in slicers.deny_rules() if r.startswith("Bash(")]
    return any(re.fullmatch(".*".join(re.escape(p) for p in r.split("*")), command, re.S) for r in rules)


@pytest.mark.parametrize("command", [
    'ls /Applications | grep -iE "slicer|bambu|orca"',
    "defaults read /Applications/OrcaSlicer.app/Contents/Info.plist",
    "S=/Applications/AnycubicSlicerNext.app/Contents/MacOS/AnycubicSlicerNext; $S --slice 0 a.3mf",
])
def test_the_shell_of_the_chat_cannot_reach_a_slicer(command):
    assert _denied(command)


@pytest.mark.parametrize("command", ["ls exports/STL", "mv MirrorCap_L.stl 2_Black/", "python3 accurate.py",
                                     "unzip -l print/Plate_1.3mf"])
def test_ordinary_commands_are_not_touched(command):
    assert not _denied(command)


def test_every_chat_starts_with_the_rules():
    for args in (stream.session_args(), stream.session_args("s1", fork=True), stream.build_args("hi")):
        given = json.loads(args[args.index("--settings") + 1])["permissions"]
        assert given == {"deny": slicers.deny_rules()}, "only denies: nothing else of the user's settings is touched"
    for prompt in (prompts.SYSTEM_PROMPT, prompts.FULL_CHAT_PROMPT):
        assert "slicer program" in prompt


def test_the_bridge_names_no_slicer_program_outside_its_ban():
    """Only comments, docstrings and texts for the user may name one; no other code string does."""
    for file in [*(ROOT / "plugin/addon").rglob("*.py"), *(ROOT / "plugin/server/src").rglob("*.py")]:
        if file.name in ("slicers.py", "prompts.py"):
            continue
        tree = ast.parse(file.read_text(encoding="utf-8"))
        docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                assert not slicers._NAME.search(node.value), (file.name, node.lineno, node.value[:80])
