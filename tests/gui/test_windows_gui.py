"""ClaudeBridge's own windows inside FreeCAD: settings by area, the export window, small questions. None is modal."""

import pytest

from freecad_bridge import client

pytestmark = pytest.mark.skipif(not client.list_instances(), reason="no running FreeCAD with ClaudeBridge")
PAGE = "from claudebridge.panel import prefs, pref_pages, window\nfrom claudebridge.bridge import settings, paths\n"


def py(code):
    return client.call("run_python", {"code": code}, timeout_s=60).result["result"]


def test_settings_have_an_area_each_and_switches_for_yes_and_no():
    r = py(PAGE + """
p = prefs.PreferencesPage()
_result = {"areas": [p.nav.item(i).text() for i in range(p.nav.count())], "pages": p.stack.count(),
           "all": sorted(p.controls) == sorted(settings.SCHEMA),
           "switches": sorted(k for k, w in p.controls.items() if isinstance(w, window.Switch))}
p.nav.setCurrentRow(3); _result["shown"] = p.stack.currentIndex()
""")
    assert r["areas"] == ["General", "Chat", "Saving", "Learning", "Advanced"] and r["pages"] == 5 and r["all"]
    assert r["switches"] == ["chat.autosave", "chat.before_after", "chat.resume_after_limit", "chat.show_sources",
                             "learning.ask_for_feedback"]
    assert r["shown"] == 3


def test_settings_are_saved_and_defaults_apply_to_the_shown_area_only():
    r = py(PAGE + """
folder = paths.bridge_dir(); before = settings.load(folder)
try:
    p = prefs.PreferencesPage(); p.loadSettings()
    p.controls["chat.show_sources"].setChecked(False); p.controls["headless.timeout_s"].setValue(900)
    p.saveSettings()
    saved = settings.load(folder)
    q = prefs.PreferencesPage(); q.loadSettings()
    again = q.values()
    q.nav.setCurrentRow(1); q.restore_defaults()
    after = q.values()
finally:
    settings.save(folder, before)
_result = [[d["chat.show_sources"], d["headless.timeout_s"]] for d in (saved, again, after)]
""")
    assert r == [[0, 900], [0, 900], [1, 900]]


def test_the_wheel_does_not_change_a_number_while_scrolling():
    assert py(PAGE + """
from PySide import QtCore, QtGui, QtWidgets
p = prefs.PreferencesPage(); s = p.controls["headless.timeout_s"]; s.setValue(600)
e = QtGui.QWheelEvent(QtCore.QPointF(5, 5), QtCore.QPointF(5, 5), QtCore.QPoint(0, 0), QtCore.QPoint(0, 120),
                      QtCore.Qt.NoButton, QtCore.Qt.NoModifier, QtCore.Qt.NoScrollPhase, False)
QtWidgets.QApplication.sendEvent(s, e)
_result = s.value()
""") == 600


def test_small_questions_do_not_block_and_answer_once():
    r = py("""
from claudebridge.panel import window
got = []
a = window.ask_text("Name", "What for.", got.append, "Old", "Rename")
first = [a.isModal(), a.field.text()]
a.field.setText("  "); empty = a.findChild(window.QtWidgets.QPushButton, "main").isEnabled()
a.field.setText(" New "); a.accept()
b = window.ask_text("Name", "What for.", got.append, "Old", otherwise=lambda: got.append("cancelled")); b.reject()
c = window.confirm("Delete?", "Gone.", "Delete", lambda: got.append("deleted")); c.reject()
d = window.confirm("Delete?", "Gone.", "Delete", lambda: got.append("deleted"))
default = [x.text() for x in d.findChildren(window.QtWidgets.QPushButton) if x.isDefault()]; d.accept()
e = window.tell("Hello", "Text"); e.accept()
_result = [first, empty, got, default, len(window._open)]
""")
    assert r == [[False, "Old"], False, ["New", "cancelled", "deleted"], ["Cancel"], 0]


@pytest.mark.parametrize("dark", [True, False])
def test_no_text_is_cut_off(dark):
    """Every wrapped text gets the height it needs, in both looks."""
    r = py(f"""
import FreeCADGui as Gui
from PySide import QtWidgets
from claudebridge.panel import prefs, signin, window
was, window.is_dark = window.is_dark, lambda: {dark}
bad = []
def look_at(w, name):
    w.show(); Gui.updateGui(); Gui.updateGui()
    for x in w.findChildren(QtWidgets.QLabel):
        if x.isVisible() and x.text() and x.wordWrap() and x.height() < x.heightForWidth(x.width()):
            bad.append([name, x.text()[:40], x.height(), x.heightForWidth(x.width())])
try:
    prefs.show(); w = prefs._window
    for i in range(w.page.nav.count()):
        w.page.nav.setCurrentRow(i); look_at(w, i)
    w.close()
    s = signin.SignInDialog(1); look_at(s, "sign in")
    s._say("A long message. " * 20); look_at(s, "sign in, long"); s.close()
    t = window.tell("Title", "Some words that go on. " * 12); look_at(t, "tell"); t.accept()
finally:
    window.is_dark = was
_result = bad
""")
    assert r == []
