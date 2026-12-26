"""Cmd+Q on a Mac: FreeCAD ends without a crash and cleans up, with models and a long chat open.

Starts its own FreeCAD (own settings, addon folder and temp folder) and sends the quit event to that process only.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from freecad_bridge import client, platforms

FREECAD = Path("/Applications/FreeCAD.app/Contents/Resources/bin/freecad")
ADDON = Path(__file__).parents[2] / "plugin" / "addon" / "ClaudeBridge"
pytestmark = pytest.mark.skipif(sys.platform != "darwin" or not FREECAD.exists(), reason="needs FreeCAD on a Mac")

QUIT = ("ObjC.import('AppKit'); "
        "$.NSRunningApplication.runningApplicationWithProcessIdentifier({pid}).terminate")
MODELS = """
from claudebridge.panel import dock
from PySide import QtWidgets
p = dock.ensure_panel()
for name in "ABC":
    d = App.newDocument(name); d.addObject("Part::Box", "B"); d.recompute()
    d.saveAs({folder!r} + "/" + name + ".FCStd")
    QtWidgets.QApplication.processEvents()
    for i in range(60):
        p.view.write("## Title\\n\\n|a|b|\\n|--|--|\\n|1|2|\\n")
        p.view.end_writing()
_result = len(p.view.entries)
"""


def test_quitting_with_models_and_a_long_chat_ends_cleanly(tmp_path, monkeypatch):
    for name in ("bridge", "temp", "data/Mod"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "data" / "Mod" / "ClaudeBridge").symlink_to(ADDON)
    env = platforms.clean_env()
    env.update(FREECAD_BRIDGE_DIR=str(tmp_path / "bridge"), FREECAD_USER_DATA=str(tmp_path / "data"),
               FREECAD_USER_TEMP=str(tmp_path / "temp"),
               QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM="1")      # stays behind the user's windows
    monkeypatch.setenv("FREECAD_BRIDGE_DIR", str(tmp_path / "bridge"))
    proc = subprocess.Popen([str(FREECAD), "-u", str(tmp_path / "user.cfg")], env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        end = time.monotonic() + 60
        while not any(i.pid == proc.pid for i in client.list_instances()):
            assert proc.poll() is None and time.monotonic() < end, "FreeCAD did not start"
            time.sleep(0.5)
        made = client.call("run_python", {"code": MODELS.format(folder=str(tmp_path))}, timeout_s=60,
                           instance=proc.pid)
        assert made.result["result"] >= 60
        for _ in range(20):                    # macOS may not know the new process as an app yet
            sent = subprocess.run(["osascript", "-l", "JavaScript", "-e", QUIT.format(pid=proc.pid)],
                                  capture_output=True, text=True, timeout=30)
            if sent.stdout.strip() == "true":
                break
            time.sleep(0.5)
        else:
            pytest.fail(f"the quit event could not be sent: {sent.stderr}")
        assert proc.wait(30) == 0, "FreeCAD crashed on quitting"
    finally:
        if proc.poll() is None:
            proc.kill()
    assert not list((tmp_path / "bridge").glob("*.sock")), "the bridge was closed"
    assert not list((tmp_path / "temp").rglob("*.lock")), "FreeCAD cleaned up after itself"
    assert os.path.getsize(tmp_path / "user.cfg") > 0, "FreeCAD saved its settings"
