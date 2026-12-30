"""The lines under the title row that always link the current files of the chat's model: the model itself and
its newest print or CAD files. A click shows the file in Finder or Explorer; nothing is opened, so no slicer starts."""

from __future__ import annotations

import os
import threading
import time
from typing import Any

import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from ..bridge import projects
from . import icons, menus
from .common import NO_DOC, _when

LOOK_EVERY = 3.0       # seconds between two looks at the model's folder


def reveal(path: str) -> None:
    from .dock import _open_path

    _open_path(path, reveal=True)


class _Link(QtWidgets.QPushButton):
    """A file name as a link, shortened in the middle when there is no room; "+2" (more files) always stays."""

    def __init__(self) -> None:
        super().__init__()
        self.whole = self.more = ""
        self.setObjectName("fileLink")
        self.setFlat(True)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)

    def show_text(self, text: str, tip: str, more: str = "") -> None:
        self.setToolTip(tip)
        if (text, more) != (self.whole, self.more):
            self.whole, self.more = text, more
            self.setAccessibleName(text + more)
            self._fit()

    def _fit(self) -> None:
        metrics = self.fontMetrics()
        room = max(20, self.width() - 4 - metrics.horizontalAdvance(self.more))
        self.setText(metrics.elidedText(self.whole, QtCore.Qt.ElideMiddle, room).replace("&", "&&") + self.more)

    def resizeEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(e)
        self._fit()


class FilesStripMixin:
    def _build_files_strip(self) -> Any:
        self.files_strip = QtWidgets.QWidget()
        self.files_strip.setObjectName("filesStrip")
        self.files_strip.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        lay = QtWidgets.QVBoxLayout(self.files_strip)
        lay.setContentsMargins(16, 5, 14, 5)
        lay.setSpacing(1)
        self.strip_icons: list[tuple[Any, str]] = []
        self.model_link, self.model_state, model_row = self._file_row("file")
        self.export_link, self.export_note, self.export_row_box = self._file_row("print")
        lay.addWidget(model_row)
        lay.addWidget(self.export_row_box)
        self.model_link.clicked.connect(lambda *_: self._file_clicked([self.model_file]))
        self.export_link.clicked.connect(lambda *_: self._file_clicked(self.shown_exports))
        self.export_menu = menus.new(self)
        self.export_menu.setToolTipsVisible(True)
        self.model_file = ""
        self.shown_exports: list[str] = []
        self.strip_for = ""                  # the model the shown files belong to
        self.look_thread: Any = None
        self.looked: tuple[str, list[str], bool, float, float] | None = None
        self.looked_at = 0.0
        self.export_row_box.hide()
        self.files_strip.hide()
        return self.files_strip

    def _file_row(self, icon: str) -> tuple[_Link, Any, Any]:
        box = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(7)
        picture = QtWidgets.QLabel()
        picture.setFixedWidth(16)
        self.strip_icons.append((picture, icon))
        link, note = _Link(), QtWidgets.QLabel()
        note.setObjectName("muted")
        note.setTextFormat(QtCore.Qt.PlainText)
        for w in (link, note):
            font = w.font()
            font.setPointSizeF(max(8.0, font.pointSizeF() * 0.9))
            w.setFont(font)
        row.addWidget(picture)
        row.addWidget(link, 1)
        row.addWidget(note)
        return link, note, box

    def _color_files_strip(self) -> None:
        if icons.available():
            for label, name in self.strip_icons:
                label.setPixmap(icons.pixmap(name, self.colors["muted"], 15, max(2.0, self.devicePixelRatioF())))

    def _show_model_files(self) -> None:
        """Called twice a second. The folder is read in a thread: it can be large or on a slow drive."""
        key = self.current_key
        doc = self._doc_for_key(key)
        saved = key != NO_DOC and not key.startswith("unsaved:")
        self.files_strip.setVisible(doc is not None or saved)
        if self.files_strip.isHidden():
            return
        if key != self.strip_for:            # another model: never show the files of the one before
            self.strip_for, self.looked, self.looked_at = key, None, 0.0
        self.model_file = key if saved else ""
        self.model_link.setEnabled(saved)
        label = doc.Label if doc is not None else os.path.splitext(os.path.basename(key))[0]
        self.model_link.show_text(os.path.basename(key) if saved else label,
                                  f"{key}\nClick: show the model file in its folder" if saved
                                  else "This model has no file yet: ask Claude to save it, or use File → Save As")
        self._look_for_files(key, label)
        _, exports, old, stamp, made = self.looked or (key, [], False, 0.0, 0.0)
        gui = Gui.getDocument(doc.Name) if doc is not None else None
        if not saved:
            state = "Not saved yet"
        elif gui is not None and gui.Modified:
            state = "Unsaved changes"
        elif doc is None and self.looked and not stamp:
            state = "File not found"
        else:
            state = f"saved {_when(stamp, short=True)}" if stamp else ""
        self.model_state.setText(state)
        self.shown_exports = exports
        self.export_row_box.setVisible(bool(exports))
        if exports:
            tip = "\n".join(exports[:12]) + ("\n…" if len(exports) > 12 else "")
            tip += "\nThe newest print or CAD files of this model. Click: show in the folder"
            if old:
                tip += "\nThe model was saved after they were made: export again if you changed it"
            self.export_link.show_text(os.path.basename(exports[0]), tip,
                                       f"  +{len(exports) - 1}" if len(exports) > 1 else "")
            self.export_note.setText("older than the model" if old else f"made {_when(made, short=True)}")

    def _look_for_files(self, key: str, label: str) -> None:
        from ..bridge import ops

        now = time.monotonic()
        if self.ending or now - self.looked_at < LOOK_EVERY or not self.isVisible() \
                or (self.look_thread is not None and self.look_thread.is_alive()):
            return
        self.looked_at = now
        root, model = ops.projects_root(), self.model_file
        folder = projects.project_folder(model, label, root)

        def work() -> None:
            exports = projects.latest_exports(folder, model, label, root)
            found = (key, exports, projects.older(exports, model), projects.changed(model),
                     max(map(projects.changed, exports), default=0.0))
            if self.strip_for == key:
                self.looked = found

        self.look_thread = threading.Thread(target=work, name="ClaudeBridge model files", daemon=True)
        self.look_thread.start()

    def _files_menu(self, files: list[str]) -> Any:
        self.export_menu.clear()
        folders = {os.path.dirname(p) for p in files}
        for path in files:
            name = os.path.basename(path)
            if len(folders) > 1:
                name = f"{os.path.basename(os.path.dirname(path))} / {name}"
            act = self.export_menu.addAction(name.replace("&", "&&"))
            act.setToolTip(path)
            act.triggered.connect(lambda _=False, p=path: self._file_clicked([p]))
        return self.export_menu

    def _file_clicked(self, files: list[str]) -> None:
        if len(files) > 1:
            self._files_menu(files).popup(self.export_link.mapToGlobal(QtCore.QPoint(0, self.export_link.height())))
        elif files and os.path.exists(files[0]):
            reveal(files[0])
        elif files and files[0]:
            self.looked_at = 0.0
            self._note(f"{os.path.basename(files[0])} is no longer in its folder.", error=True)
