"""What the panel adds under an answer that changed the model: a before and an after picture, buttons that
export or check without Claude, and the list of the model's files. All of it runs on this computer and
costs no tokens."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
from typing import Any

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from ..bridge import paths, projects, settings
from ..printkit import running
from . import debuglog, look, sources, updates, window
from .common import _when

SIZE = (560, 420)
CELL = 4             # the pictures are compared in cells of this many pixels


def _view(doc: Any) -> Any:
    """The document's 3D view, or None (a drawing page or a table has no camera)."""
    gdoc = Gui.getDocument(doc.Name) if doc is not None else None
    view = getattr(gdoc, "ActiveView", None)
    return view if view is not None and hasattr(view, "getCamera") and hasattr(view, "saveImage") else None


def _shows_something(doc: Any) -> bool:
    return any(getattr(getattr(o, "ViewObject", None), "Visibility", False)
               and (hasattr(o, "Shape") or hasattr(o, "Mesh")) for o in doc.Objects)


def _shoot(view: Any, camera: str | None, fit: bool = False) -> str:
    """A picture from the given camera (or fitted, from the usual corner); the user's own view stays as it is."""
    folder = os.path.join(paths.bridge_dir(), "history", "img")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**6:06d}.png")
    own = view.getCamera()
    animated = view.isAnimationEnabled() if hasattr(view, "isAnimationEnabled") else False
    if animated:
        view.setAnimationEnabled(False)
    try:
        if camera:
            view.setCamera(camera)
        elif fit:
            view.viewIsometric()
            view.fitAll()
        view.saveImage(path, *SIZE, "Current")
    finally:
        view.setCamera(own)
        if animated:
            view.setAnimationEnabled(True)
    return path


def _small(image: QtGui.QImage) -> tuple[bytes, int, int]:
    s = image.convertToFormat(QtGui.QImage.Format_RGB32).scaled(
        SIZE[0] // CELL, SIZE[1] // CELL, QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation)
    return bytes(s.constBits()), s.width(), s.height()


def _mark(before: str, after: str) -> bool:
    """Outline in the after picture what differs from the before picture. False: nothing to see from here."""
    a, b = QtGui.QImage(before), QtGui.QImage(after)
    if a.isNull() or b.isNull():
        return False
    small_a, w, h = _small(a)
    small_b, _, _ = _small(b)
    cells = look.changed_cells(small_a, small_b, w, h)
    if not cells:
        return False
    if len(cells) < 0.6 * w * h:                  # nearly everything changed: an outline would say nothing
        b = b.convertToFormat(QtGui.QImage.Format_RGB32)
        painter = QtGui.QPainter(b)
        painter.setPen(QtGui.QPen(QtGui.QColor(look.ACCENT), 2))
        fx, fy = b.width() / w, b.height() / h
        for x0, y0, x1, y1 in look.outline(cells, grow=2):
            painter.drawLine(round(x0 * fx), round(y0 * fy), round(x1 * fx), round(y1 * fy))
        painter.end()
        b.save(after, "PNG")
    return True


class ResultsMixin:
    quick_job: QtCore.QProcess | None
    before_picture: dict[str, Any] | None
    last_pair: tuple[str, str]
    tool_inputs: dict[str, dict[str, Any]]
    shown_pictures: set[str]
    came_from: dict[str, str]
    files_dialog: QtWidgets.QDialog | None

    # ----- what Claude looks at and where it comes from

    def _sources_on(self) -> bool:
        return bool(settings.load(paths.bridge_dir())["chat.show_sources"])

    def _source_start(self, tool_id: str, name: str, inp: dict[str, Any]) -> None:
        self.tool_inputs[tool_id] = inp
        self.came_from.update(sources.downloads(str(inp.get("command") or "")))
        web = sources.web_start(name, inp, self._theme())
        if web and self._sources_on():
            self.view.web(web)

    def _source_result(self, name: str, ev: dict[str, Any]) -> None:
        inp = self.tool_inputs.pop(str(ev.get("id")), {})
        if ev.get("is_error") or not self._sources_on():
            return
        web = sources.web_found(name, str(ev.get("content") or ""), self._theme())
        if web:
            self.view.web(web)
        images = ev.get("images") or []
        try:
            self._show_seen(name, inp, images)
        except OSError as e:                             # a full disk must not stop the chat
            debuglog.log("picture_failed", when="seen", error=repr(e))

    def _show_seen(self, name: str, inp: dict[str, Any], images: list[tuple[str, str]]) -> None:
        if not images:
            return
        folder = os.path.join(paths.bridge_dir(), "history", "img", "seen")
        labels = sources.captions(name, inp, len(images), self.came_from)
        width = 640 if sources.is_wide(name, inp) else 260
        for label, (kind, data) in list(zip(labels, images, strict=True))[:sources.MAX_PICTURES]:
            path = sources.save_picture(folder, kind, data)
            if path is None or path in self.shown_pictures:
                continue
            self.shown_pictures.add(path)
            self._show_pictures_row([(label, path)], width)
        if len(images) > sources.MAX_PICTURES:
            self._note(f"{len(images) - sources.MAX_PICTURES} more pictures")
        sources.prune(folder)

    def _show_pictures_row(self, pictures: list[tuple[str, str]], width: int, caption: str = "") -> None:
        self.view.add("pictures", pictures=[list(p) for p in pictures], caption=caption, width=width)

    # ----- before and after

    def _pictures_on(self) -> bool:
        return bool(settings.load(paths.bridge_dir())["chat.before_after"])

    def _picture_before(self) -> None:
        self.before_picture = None
        doc = App.ActiveDocument
        try:
            view = _view(doc)
            if view is None or not self._pictures_on() or not _shows_something(doc):
                return
            self.before_picture = {"doc": doc.Name, "camera": view.getCamera(), "path": _shoot(view, None)}
        except Exception as e:  # noqa: BLE001 - a picture must never keep a message from being sent
            debuglog.log("picture_failed", when="before", error=repr(e))

    def _picture_after(self) -> None:
        before, self.before_picture = self.before_picture, None
        try:
            self._show_pictures(before)
        except Exception as e:  # noqa: BLE001
            debuglog.log("picture_failed", when="after", error=repr(e))

    def _show_pictures(self, before: dict[str, Any] | None) -> None:
        changed = (getattr(self, "last_summary", None) or {}).get("documents") or []
        name = before["doc"] if before and (before["doc"] in changed or not changed) else next(iter(changed), "")
        if name not in App.listDocuments() or not self._pictures_on():
            return
        doc = App.getDocument(name)
        view = _view(doc)
        if view is None or not _shows_something(doc):
            return
        if before and before["doc"] == name:
            after = _shoot(view, before["camera"])
            if _mark(before["path"], after):
                self.last_pair = (before["path"], after)
                self._show_pictures_row([("Before", before["path"]), ("After, changes outlined", after)], 380)
                return
            os.unlink(after)
            os.unlink(before["path"])
            caption = "The change is not visible from your view, so this shows the whole model."
        else:
            caption = ""
        after = _shoot(view, None, fit=True)
        self.last_pair = ("", after)
        self._show_pictures_row([("After", after)], 460, caption)

    # ----- buttons that work without Claude

    def _quick_buttons(self) -> None:
        doc = App.ActiveDocument
        if doc is None:
            return
        self._append_buttons([("Export 3MF", f"quick:3mf:{doc.Name}", "option"),
                              ("Only the selected part", f"quick:part:{doc.Name}", "option"),
                              ("Check print", f"quick:check:{doc.Name}", "option")])

    def _quick(self, what: str, name: str) -> None:
        from ..addon import _state

        executor = _state.get("executor")
        if name not in App.listDocuments():
            self._note("This model is no longer open.", error=True)
            return
        if self.quick_job is not None or running.active():
            self._note("The last export or check is still running.")
            return
        if executor is not None and executor.busy:
            self._note("Claude is changing the model right now. Try again when this step is done.")
            return
        doc = App.getDocument(name)
        try:
            if what == "check":
                self._quick_check(doc)
            elif what in ("3mf", "part"):
                self._quick_export(doc, what == "part")
        except Exception as e:  # noqa: BLE001 - shown to the user, with the reason
            self.quick_job = None
            self.status.setText("")
            debuglog.log("quick_failed", what=what, error=repr(e))
            self._note(f"That did not work: {e}", error=True)

    def _run_quick(self, command: list[str], env: Any, label: str, done: Any, progress: str = "") -> None:
        proc = QtCore.QProcess(self)
        proc.setProcessEnvironment(env)
        proc.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        proc.setStandardInputFile(QtCore.QProcess.nullDevice())
        started = time.time()
        shown = running.begin(label, proc.kill, progress)      # the strip above the text field

        def finished(*_: Any) -> None:
            if self.quick_job is not proc:
                return
            output = bytes(proc.readAll()).decode("utf-8", "replace")
            self.status.setText("")
            debuglog.log("quick", what=label, seconds=round(time.time() - started, 1))
            try:
                if shown.state != "stopped":
                    done(output)
                    shown.end(True)
            except Exception as e:  # noqa: BLE001
                shown.end(False, str(e))
                debuglog.log("quick_failed", what=label, error=repr(e), output=output[-600:])
                self._note(f"{label} failed: {e}", error=True)
            self.quick_job = None
            proc.deleteLater()

        def failed(err: Any) -> None:
            if err == QtCore.QProcess.FailedToStart:       # "finished" never comes then
                self.quick_job = None
                self.status.setText("")
                shown.end(False, proc.errorString())
                self._note(f"{label} could not start: {proc.errorString()}", error=True)

        proc.finished.connect(finished)
        proc.errorOccurred.connect(failed)
        self.quick_job = proc
        self.status.setText(f"{label}…")
        proc.start(command[0], command[1:])

    def _quick_export(self, doc: Any, part: bool) -> None:
        from ..bridge import ops
        from ..printkit import dialog, plan

        only, label = None, doc.Label
        if part:
            printable = {o["name"] for o in dialog.collect(doc)}
            chosen = [o for o in Gui.Selection.getSelection(doc.Name) if o.Name in printable]
            if not chosen:
                self._note("Select the part in the 3D view or the model tree first, then press the button again.")
                return
            only = [o.Name for o in chosen]
            label = " + ".join(o.Label for o in chosen[:3])
        saved = App.ParamGet(dialog.PARAMS).GetString("Printer", "")
        printer = (dialog.printer_preset(saved) if saved else None) or next(iter(plan.PRINTERS.items()))
        options = dialog.options_for(doc, printer, False, "pins", "en", only=only)
        if not options["colors"]:
            self._note("Nothing visible to export: show the parts first.")
            return
        options.update(name="model", moving=[])            # one file; the 3D print dialog makes the kit
        exports = os.path.join(ops.project_folder(doc), projects.SUBFOLDERS["export"])
        work = os.path.join(paths.bridge_dir(), "quick-export")
        shutil.rmtree(work, ignore_errors=True)            # our own scratch folder
        job = dialog.prepare(doc, options, work)

        def done(output: str) -> None:
            try:
                result = dialog.finish(job, output, with_guide=False)
                if not result["ok"]:
                    raise RuntimeError(result["why"])
                made = [p for p in projects.files(work) if p.lower().endswith(".3mf")]
                if not made:
                    raise RuntimeError("no 3MF file was written")
                os.makedirs(exports, exist_ok=True)
                target = projects.free_name(exports, label, ".3mf")
                shutil.copyfile(made[0], target)
            finally:
                shutil.rmtree(work, ignore_errors=True)
                shutil.rmtree(job["work"], ignore_errors=True)
            self._append(look.files_table([target], self._theme(), _browser()))

        self._run_quick([*dialog._freecadcmd(), job["script"]], dialog._environment(),
                        f"Exporting {label} as 3MF", done, os.path.join(job["work"], running.FILE))

    def _quick_check(self, doc: Any) -> None:
        from .claude_process import child_env

        root = paths.load_config().get("plugin_root") or ""
        env = child_env()
        uvx = updates.find_tool("uvx", env.get("PATH", ""))
        if not uvx or not os.path.isdir(os.path.join(root, "server")):
            raise RuntimeError("the print check needs the freecad plugin; run /freecad:setup in Claude Code")
        qenv = QtCore.QProcessEnvironment()
        for k, v in {**env, "FREECAD_BRIDGE_INSTANCE": str(os.getpid())}.items():
            qenv.insert(k, v)

        def done(output: str) -> None:
            line = next((ln for ln in reversed(output.splitlines()) if ln.startswith("{")), "")
            report = json.loads(line) if line else {"error": output.strip()[-300:] or "no answer"}
            if report.get("error"):
                raise RuntimeError(report["error"])
            self._append(look.check_table(report, self._theme()))

        self._run_quick([uvx, "--from", os.path.join(root, "server"), "freecad-bridge", "check-print",
                         "--doc", doc.Name], qenv, "Checking the print", done)

    # ----- the model's files

    def show_files(self) -> None:
        from ..bridge import ops

        doc = App.ActiveDocument
        if doc is None:
            self._note("No document is open.")
            return
        if self.files_dialog is not None:
            self.files_dialog.close()
        folder = ops.project_folder(doc)
        found = projects.files(folder)
        if doc.FileName and doc.FileName not in found and os.path.isfile(doc.FileName):
            found.append(doc.FileName)
        dlg = _FilesDialog(doc.Label, folder, found, Gui.getMainWindow())
        self.files_dialog = dlg
        dlg.finished.connect(lambda *_: self._files_closed(dlg))
        dlg.show()

    def _files_closed(self, dlg: QtWidgets.QDialog) -> None:
        if self.files_dialog is dlg:
            self.files_dialog = None
        dlg.deleteLater()


def _browser() -> str:
    return {"darwin": "Finder", "win32": "Explorer"}.get(sys.platform, "folder")


class _FilesDialog(window.Window):
    def __init__(self, label: str, folder: str, found: list[str], parent: Any = None) -> None:
        super().__init__(f"Files of {label}", parent)
        self.resize(600, 460)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(8)
        lay.addWidget(window.label(f"Files of {label}", "title"))
        lay.addWidget(window.label(folder, "muted"))
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search, e.g. 3mf")
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)
        self.list = QtWidgets.QListWidget()
        self.list.setObjectName("files")
        self.list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)     # long paths: in the tooltip
        self.list.setTextElideMode(QtCore.Qt.ElideMiddle)
        self.list.setAccessibleName("Files")
        for path in found:
            rel = os.path.relpath(path, folder)
            item = QtWidgets.QListWidgetItem(f"{path if rel.startswith('..') else rel}\n{_when(os.path.getmtime(path))}"
                                             f" · {_size(os.path.getsize(path))}")
            item.setData(QtCore.Qt.UserRole, path)
            item.setToolTip(path)
            self.list.addItem(item)
        self.list.itemDoubleClicked.connect(lambda _i: self._open(False))
        self.list.currentItemChanged.connect(lambda *_: self._enable())
        lay.addWidget(self.list, 1)
        if not found:
            lay.addWidget(window.label("No files yet. Exports of this model will show up here.", "muted"))
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        self.reveal_btn = window.button(f"Show in {_browser()}", lambda: self._open(True))
        self.open_btn = window.button("Open", lambda: self._open(False), main=True)
        row.addWidget(self.reveal_btn)
        row.addWidget(self.open_btn)
        lay.addLayout(row)
        if found:
            self.list.setCurrentRow(0)
        self._enable()

    def _filter(self, text: str) -> None:
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(text.lower() not in item.text().lower())

    def _enable(self) -> None:
        for b in (self.open_btn, self.reveal_btn):
            b.setEnabled(self.list.currentItem() is not None)

    def _open(self, reveal: bool) -> None:
        from .dock import _open_path

        item = self.list.currentItem()
        if item is not None:
            _open_path(item.data(QtCore.Qt.UserRole), reveal)


def _size(n: float) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1000:
            return f"{n:.0f} {unit}" if unit != "MB" else f"{n:.1f} MB"
        n /= 1000
    return f"{n:.1f} GB"
