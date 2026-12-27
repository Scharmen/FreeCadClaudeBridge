"""The button's dialog: asks for the printer and how to assemble, only when the export is used, then runs it."""

from __future__ import annotations

import json
import os
import tempfile
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from ..bridge import childenv
from ..panel import icons, window
from ..panel.chat_view import Flow
from . import guide, plan, running

PARAMS = "User parameter:BaseApp/Preferences/Mod/ClaudeBridge/PrintExport"
SCRIPT = """\
import json, sys
if not getattr(sys, "_fcb_print_export", False):   # freecadcmd can run a script twice
    sys._fcb_print_export = True
    sys.path.insert(0, {addon!r})
    from claudebridge.printkit import engine
    report = engine.run({path!r}, json.load(open({options!r}, encoding="utf-8")), {out!r})
    print("\\nFCB_PRINT_OK", flush=True)
"""
GREY = "#8a8880"           # readable on light and dark, as the arrows of the fields
_open: list[Any] = []


def language() -> str:
    return "de" if QtCore.QLocale.system().name().startswith("de") else "en"


def _hex(color: Any) -> str:
    return "#" + "".join(f"{min(255, max(0, round(c * 255))):02x}" for c in color[:3])


def _object_color(o: Any) -> str:
    v = getattr(o, "ViewObject", None)
    if v is None:
        return "#808080"
    appearance = getattr(v, "ShapeAppearance", None)
    if appearance:
        return _hex(appearance[0].DiffuseColor)
    return _hex(getattr(v, "ShapeColor", (0.5, 0.5, 0.5)))


def collect(doc: Any) -> list[dict[str, Any]]:
    """The visible results of the document: name, label, colour and bounding box."""
    out = []
    for o in doc.Objects:
        view = getattr(o, "ViewObject", None)
        if view is None or not view.Visibility or o.TypeId in ("App::Part", "App::DocumentObjectGroup"):
            continue
        if o.TypeId.startswith("Mesh::"):
            box = o.Mesh.BoundBox
        elif hasattr(o, "Shape") and o.Shape.Solids:
            box = o.Shape.BoundBox
        else:
            continue
        out.append({"name": o.Name, "label": o.Label, "color": _object_color(o),
                    "lo": [box.XMin, box.YMin, box.ZMin], "hi": [box.XMax, box.YMax, box.ZMax]})
    return out


class Chip(QtWidgets.QPushButton):
    """A name that is on (with a tick) or off."""

    def __init__(self, text: str, on: bool) -> None:
        super().__init__()
        self.setObjectName("chip")
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setToolTip(text)
        self.setAccessibleName(text)
        self.name = text if len(text) <= 44 else text[:42].rstrip(" ,") + "…"
        self.toggled.connect(self._show)
        self.setChecked(on)
        self._show(on)

    def _show(self, on: bool) -> None:
        self.setText(("✓ " if on else "+ ") + self.name)


def default_folder(doc: Any) -> str:
    from ..bridge import ops

    return os.path.join(ops.project_folder(doc), "print")


class PrintDialog(window.Window):
    """What most people need is in view: the printer, what to make, where to. The printer's data shows for an own
    printer only, rare choices are folded away."""

    def __init__(self, doc: Any, parent: Any = None) -> None:
        self.t = plan.TEXT[language()]
        super().__init__(self.t["dialog"], parent)
        self.doc = doc
        self.lang = language()
        self.items = collect(doc)
        self.params = App.ParamGet(PARAMS)
        self.proc: Any = None
        self.shown: Any = None                     # this export for the strip in the chat
        self.ticker = QtCore.QTimer(self)
        self.ticker.setInterval(500)
        self.ticker.timeout.connect(self._tick)
        self.job: dict[str, str] = {}
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.moving = plan.detect_moving(self.items)
        parts = [window.label(doc.Label, "title"), window.label(self._summary(), "muted"), self._printer_card(),
                 window.label(self.t["make"], "heading"), self._make_card()]
        moving = self._moving_card()
        if self.moving:
            parts += [window.label(self.t["moving"], "heading"), moving]
        parts += [self._more_button(), self.more]
        self.content = window.column(*parts)
        self.area = window.scrolled(self.content)
        lay.addWidget(self.area, 1)
        lay.addWidget(self._footer())
        window.guard_wheel(self)
        self.printer.currentTextChanged.connect(self._printer_changed)
        for w in (*self.bed, self.nozzle, self.slots):
            w.valueChanged.connect(self._show_specs)
        for w in (self.whole, self.split):
            w.toggled.connect(self._choice_changed)
        self._printer_changed(self.printer.currentText())
        self._choice_changed()
        self.resize(560, 640)

    def _summary(self) -> str:
        if not self.items:
            return self.t["no_objects"]
        size = [max(o["hi"][i] for o in self.items) - min(o["lo"][i] for o in self.items) for i in range(3)]
        x, y, z = (f"{v:.0f}" for v in size)
        return self.t["summary"].format(n=len(self.items), c=self._colors(), x=x, y=y, z=z)

    def _colors(self) -> int:
        return len(set(plan.group_colors({o["name"]: o["color"] for o in self.items}).values()))

    def _printer_card(self) -> Any:
        card = window.Card()
        self.printer = QtWidgets.QComboBox()
        self.printer.addItems([*plan.PRINTERS, self.t["custom"]])
        self.printer.setMinimumWidth(200)
        saved = self.params.GetString("Printer", "")
        if saved and self.printer.findText(saved) >= 0:
            self.printer.setCurrentText(saved)
        card.row(self.t["printer"], self.printer, " ")
        self.specs = card.rows[0].findChild(QtWidgets.QLabel, "muted")
        self.bed = [self._spin(50, 2000, 250) for _ in range(3)]
        beds = QtWidgets.QHBoxLayout()
        beds.setSpacing(6)
        for axis, s in zip("XYZ", self.bed, strict=True):
            s.setAccessibleName(f"{self.t['bed']} {axis}")
            s.setFixedWidth(78)
            beds.addWidget(s)
        self.nozzle = QtWidgets.QDoubleSpinBox()
        self.nozzle.setRange(0.02, 1.2)
        self.nozzle.setSingleStep(0.1)
        self.nozzle.setValue(0.4)
        self.slots = self._spin(1, 16, 1)
        self.process = QtWidgets.QComboBox()
        self.process.addItems(["FDM", "Resin"])
        self.process.currentIndexChanged.connect(self._show_specs)
        self.own_rows = [card.row(self.t[key], w) for key, w in (("bed", beds), ("nozzle", self.nozzle),
                                                                 ("slots", self.slots), ("process", self.process))]
        return card

    def _make_card(self) -> Any:
        card = window.Card()
        self.whole, self.split = window.Switch(), window.Switch()
        self.whole.setChecked(True)
        card.row(self.t["whole_t"], self.whole, self.t["whole_h"])
        card.row(self.t["split_t"], self.split, self.t["split_h"])
        self.join = QtWidgets.QComboBox()
        self.join.addItem(self.t["pins_s"], "pins")
        self.join.addItem(self.t["glue_s"], "glue")
        self.join.setCurrentIndex(max(0, self.join.findData(self.params.GetString("Join", "pins"))))
        self.join_row = card.row(self.t["join"], self.join, self.t["join_h"])
        return card

    def _moving_card(self) -> Any:
        card = window.Card()
        names = {o["name"]: o["label"] for o in self.items}
        self.moving_boxes = [Chip(", ".join(names[n] for n in m["objects"]), bool(m["checked"])) for m in self.moving]
        if self.moving_boxes:
            card.row("", Flow(self.moving_boxes), self.t["moving_h"], wide=True)
        return card

    def _more_button(self) -> Any:
        self.details = QtWidgets.QPushButton()
        self.details.setObjectName("fold")
        self.details.setCheckable(True)
        self.details.setAutoDefault(False)
        self.details.setCursor(QtCore.Qt.PointingHandCursor)
        self.more = window.Card()
        self.merge = window.Switch()
        self.more.row(self.t["merge_t"], self.merge, self.t["merge_h"])
        self.guide_lang = QtWidgets.QComboBox()
        self.guide_lang.addItems(["Deutsch", "English"])
        self.guide_lang.setCurrentIndex(0 if self.params.GetString("Language", self.lang) == "de" else 1)
        self.more.row(self.t["guide_lang"], self.guide_lang)

        show_it = QtCore.QTimer(self)               # what was unfolded must be in view, once it has its size
        show_it.setSingleShot(True)
        show_it.timeout.connect(lambda: self.area.ensureWidgetVisible(self.more))

        def fold(opened: bool) -> None:
            self.more.setVisible(opened)
            if icons.available():
                self.details.setIcon(QtGui.QIcon(icons.pixmap("down" if opened else "right", GREY)))
                self.details.setText(self.t["more"])
            else:
                self.details.setText(("–  " if opened else "+  ") + self.t["more"])
            if opened:
                show_it.start()

        self.details.toggled.connect(fold)
        fold(False)
        return self.details

    def _footer(self) -> Any:
        footer = QtWidgets.QFrame()
        footer.setObjectName("footer")
        lay = QtWidgets.QVBoxLayout(footer)
        lay.setContentsMargins(20, 12, 20, 14)
        lay.setSpacing(8)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(8)
        self.folder = QtWidgets.QLineEdit(default_folder(self.doc))
        self.folder.setAccessibleName(self.t["folder_t"])
        name = window.label(self.t["folder_t"])
        name.setWordWrap(False)
        row.addWidget(name)
        row.addWidget(self.folder, 1)
        row.addWidget(window.button(self.t["choose"], self._pick))
        lay.addLayout(row)
        self.state = window.label("", "muted")
        self.state.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.state.hide()
        lay.addWidget(self.state)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 0)
        self.bar.hide()
        lay.addWidget(self.bar)
        buttons = QtWidgets.QHBoxLayout()
        buttons.setSpacing(8)
        self.open_btn = window.button(self.t["open"], self._open_folder)
        self.open_btn.hide()
        self.start_btn = window.button(self.t["start"], self.start, main=True)
        buttons.addStretch(1)
        buttons.addWidget(self.open_btn)
        buttons.addWidget(window.button(self.t["close"], self.reject))
        buttons.addWidget(self.start_btn)
        lay.addLayout(buttons)
        return footer

    def _say(self, text: str, error: bool = False) -> None:
        self.state.setObjectName("error" if error else "muted")
        self.state.setText(text)
        self.state.setVisible(bool(text))
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)

    def _choice_changed(self, *_: Any) -> None:
        self.join_row.setVisible(self.split.isChecked())
        nothing = not (self.whole.isChecked() or self.split.isChecked())
        if self.proc is None or self.proc.state() == QtCore.QProcess.NotRunning:
            self.start_btn.setEnabled(not nothing and bool(self.items))
            self._say(self.t["pick_one"] if nothing else "")

    def _show_specs(self, *_: Any) -> None:
        slots = self.slots.value()
        self.specs.setText(self.t["specs"].format(
            bed=" × ".join(str(s.value()) for s in self.bed), nozzle=f"{self.nozzle.value():g}",
            slots=self.t["slots_1"] if slots == 1 else self.t["slots_n"].format(n=slots),
            process=self.process.currentText()).replace(" ", "\u00a0").replace("\u00a0·\u00a0", "\u00a0· "))

    @staticmethod
    def _spin(low: int, high: int, value: int) -> Any:
        s = QtWidgets.QSpinBox()
        s.setRange(low, high)
        s.setValue(value)
        return s

    def _printer_changed(self, text: str) -> None:
        preset = plan.PRINTERS.get(text)
        for row in self.own_rows:
            row.setVisible(preset is None)
        if preset:
            for s, v in zip(self.bed, preset["bed"], strict=True):
                s.setValue(v)
            self.nozzle.setValue(preset["nozzle"])
            self.slots.setValue(preset["slots"])
            self.process.setCurrentIndex(1 if preset["process"] == "resin" else 0)
        self._show_specs()
        self._split_default()

    def _split_default(self) -> None:
        """One print unless it cannot work: too many colours for the printer, or too big for its bed."""
        colors = self._colors()
        fits = all(max(o["hi"][i] for o in self.items) - min(o["lo"][i] for o in self.items) <= s.value()
                   for i, s in enumerate(self.bed)) if self.items else True
        changes = plan.color_layers([(o["color"], o["lo"][2], o["hi"][2]) for o in self.items])["changes"]
        self.split.setChecked(plan.split_needed(colors, self.slots.value(), fits, changes))

    def _pick(self) -> None:
        path = QtWidgets.QFileDialog.getExistingDirectory(self, self.t["folder_t"], self.folder.text())
        if path:
            self.folder.setText(path)

    def _open_folder(self) -> None:
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.folder.text()))

    def options(self) -> dict[str, Any]:
        chosen = [{k: m[k] for k in ("objects", "axis", "axle")}
                  for m, c in zip(self.moving, self.moving_boxes, strict=True) if c.isChecked()]
        return {"name": self.doc.Label, "lang": "de" if self.guide_lang.currentIndex() == 0 else "en",
                "whole": self.whole.isChecked(),
                "split": self.split.isChecked(), "join": self.join.currentData(),
                "merge_colors": self.merge.isChecked(),
                "colors": {o["name"]: o["color"] for o in self.items}, "moving": chosen,
                "printer": {"name": self.printer.currentText(), "bed": [s.value() for s in self.bed],
                            "nozzle": self.nozzle.value(), "slots": self.slots.value(),
                            "process": "resin" if self.process.currentIndex() == 1 else "fdm"}}

    def start(self) -> None:
        if not self.items:
            self._say(self.t["no_objects"])
            return
        if running.active():
            self._say(self.t["other"], error=True)
            return
        options = self.options()
        self.params.SetString("Printer", self.printer.currentText())
        self.params.SetString("Join", options["join"])
        self.params.SetString("Language", options["lang"])
        self.start_btn.setEnabled(False)
        self.open_btn.hide()
        self.bar.show()
        self._say(self.t["working"])
        self.job = prepare(self.doc, options, self.folder.text())
        self.proc = QtCore.QProcess(self)
        self.proc.setProcessEnvironment(_environment())
        self.proc.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        self.proc.finished.connect(self._finished)
        command = _freecadcmd()
        self.shown = running.begin(f"3D print export: {self.doc.Label}", self.proc.kill,
                                   os.path.join(self.job["work"], running.FILE), keep=True)
        self.proc.errorOccurred.connect(self._not_started)
        self.proc.start(command[0], [*command[1:], self.job["script"]])
        self.bar.setRange(0, 1000)
        self.ticker.start()

    def _tick(self) -> None:
        step = running.read(self.shown.progress)
        self._say(running.words(step, self.lang))
        self.bar.setValue(max(15, round(1000 * running.share(step))))

    def _not_started(self, err: Any) -> None:
        if err == QtCore.QProcess.FailedToStart:           # "finished" never comes then
            self._ended()
            self.shown.end(False, self.proc.errorString())
            self._say(f"{self.t['failed_t']} {self.proc.errorString()}", error=True)

    def _ended(self) -> None:
        self.ticker.stop()
        self.bar.hide()
        self.start_btn.setEnabled(True)

    def _finished(self, *_args: Any) -> None:
        self._ended()
        output = bytes(self.proc.readAll()).decode("utf-8", "replace")
        if self.shown.state == "stopped":
            self._say(self.t["stopped"])
            return
        try:
            result = finish(self.job, output)
        except Exception as e:  # noqa: BLE001 - shown to the user, with the reason
            result = {"ok": False, "why": str(e)}
        self.shown.end(result["ok"], f"{result['pieces']} parts, with guide" if result["ok"] else result["why"],
                       self.folder.text())
        if result["ok"]:
            self._say(self.t["done"].format(n=result["pieces"], path=self.folder.text()))
            self.open_btn.show()
        else:
            self._say(f"{self.t['failed_t']} {result['why']}", error=True)


def _freecadcmd() -> list[str]:
    from .. import addon

    command = addon._freecadcmd_info(App.getHomePath()).get("freecadcmd_cmd")
    if not command:
        raise RuntimeError("freecadcmd not found")
    return list(command)


def _clean() -> dict[str, str]:
    return childenv.clean_child_env(dict(os.environ), App.getHomePath())


def _environment() -> Any:
    env = QtCore.QProcessEnvironment()
    for k, v in _clean().items():
        env.insert(k, v)
    return env


def prepare(doc: Any, options: dict[str, Any], folder: str) -> dict[str, str]:
    """Save a copy, write the options and the script; the open document stays as it is."""
    os.makedirs(folder, exist_ok=True)
    work = tempfile.mkdtemp(prefix="print-")
    copy = os.path.join(work, "copy.FCStd")
    doc.saveCopy(copy)
    opts = os.path.join(work, "options.json")
    with open(opts, "w", encoding="utf-8") as f:
        json.dump({**options, "progress": os.path.join(work, running.FILE)}, f)
    addon_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    script = os.path.join(work, "run.py")
    with open(script, "w", encoding="utf-8") as f:
        f.write(SCRIPT.format(addon=addon_dir, path=copy, options=opts, out=folder))
    return {"work": work, "script": script, "folder": folder, "lang": options.get("lang", "en")}


def finish(job: dict[str, str], output: str, with_guide: bool = True) -> dict[str, Any]:
    """After the job: make the guide, say what happened."""
    if "FCB_PRINT_OK" not in output:
        lines = [ln for ln in output.splitlines() if ln.strip()]
        return {"ok": False, "why": "\n".join(lines[-4:])[:600]}
    with open(os.path.join(job["folder"], "report.json"), encoding="utf-8") as f:
        report = json.load(f)
    if report.get("plan_only") or not with_guide:
        return {"ok": True, "guide": None, "pieces": plan.print_count(report), "report": report}
    name = "Anleitung.pdf" if report.get("lang") == "de" else "Assembly_guide.pdf"
    pdf = guide.build(report, job["folder"], os.path.join(job["folder"], name))
    return {"ok": True, "guide": pdf, "pieces": plan.print_count(report)}


def export_now(doc: Any, options: dict[str, Any], folder: str) -> dict[str, Any]:
    """The whole export, waiting for it: for tests and for callers without a dialog."""
    import subprocess

    job = prepare(doc, options, folder)
    done = subprocess.run([*_freecadcmd(), job["script"]], capture_output=True, text=True, env=_clean(),
                          stdin=subprocess.DEVNULL, cwd=job["work"], timeout=900)
    return finish(job, done.stdout + done.stderr)


def printer_preset(name: str) -> tuple[str, dict[str, Any]] | None:
    """A printer preset by (part of) its name, case-insensitive."""
    want = "".join(ch for ch in name.lower() if ch.isalnum())
    for key, preset in plan.PRINTERS.items():
        if want and want in "".join(ch for ch in key.lower() if ch.isalnum()):
            return key, preset
    return None


def options_for(doc: Any, printer: tuple[str, dict[str, Any]], split: bool, join: str, lang: str,
                merge_colors: bool = False, only: list[str] | None = None) -> dict[str, Any]:
    """The dialog's options without the dialog: what is visible (or only the named objects), its colours,
    everything that turns."""
    items = [o for o in collect(doc) if only is None or o["name"] in only]
    moving = [{k: m[k] for k in ("objects", "axis", "axle")} for m in plan.detect_moving(items)]
    name, preset = printer
    return {"name": doc.Label, "lang": lang, "whole": True, "split": split, "join": join, "merge_colors": merge_colors,
            "colors": {o["name"]: o["color"] for o in items}, "moving": moving,
            "printer": {"name": name, "bed": list(preset["bed"]), "nozzle": preset["nozzle"],
                        "slots": preset["slots"], "process": preset["process"]}}


def start_export(doc: Any, options: dict[str, Any], folder: str) -> tuple[Any, dict[str, str]]:
    """Start the job in freecadcmd and do not wait for it: (process, job for finish_export)."""
    import subprocess

    job = prepare(doc, options, folder)
    with open(os.path.join(job["work"], "out.txt"), "w", encoding="utf-8") as log:
        proc = subprocess.Popen([*_freecadcmd(), job["script"]], stdout=log, stderr=subprocess.STDOUT,
                                env=_clean(), stdin=subprocess.DEVNULL, cwd=job["work"])
    return proc, job


def finish_export(job: dict[str, str]) -> dict[str, Any]:
    with open(os.path.join(job["work"], "out.txt"), encoding="utf-8", errors="replace") as f:
        return finish(job, f.read())


def show() -> None:
    doc = App.ActiveDocument
    parent = Gui.getMainWindow()
    if doc is None or not collect(doc):
        window.tell(plan.TEXT[language()]["dialog"], plan.TEXT[language()]["no_objects"], parent)
        return
    dialog = PrintDialog(doc, parent)
    _open.append(dialog)
    dialog.finished.connect(lambda *_a, d=dialog: _open.remove(d) if d in _open else None)
    dialog.show()
