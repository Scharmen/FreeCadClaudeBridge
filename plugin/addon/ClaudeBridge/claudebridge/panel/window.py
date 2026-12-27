"""The look of ClaudeBridge's own windows: the chat's colours, cards with one setting per row, switches instead of
"1 = yes", and small questions that do not stop the bridge (a modal dialog in a Python call holds the GUI thread)."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from PySide import QtCore, QtGui, QtWidgets

from . import look, skin

IMAGES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")
_open: list[Any] = []                  # small questions stay alive while they are open


def is_dark() -> bool:
    """FreeCAD's theme, from the colour it gives a text field (as in the chat)."""
    probe = QtWidgets.QTextBrowser()
    probe.ensurePolished()
    dark = probe.palette().base().color().lightness() < 128
    probe.deleteLater()
    return dark


def dress(widget: Any) -> dict[str, str]:
    """Give a widget and everything in it the chat's look; returns the colours."""
    colors = look.theme(is_dark())
    widget.setObjectName("claudeWindow")
    widget.setAttribute(QtCore.Qt.WA_StyledBackground, True)
    widget.setStyleSheet(skin.window_sheet(colors, IMAGES))
    for w in widget.findChildren(Switch):
        w.colors = colors
        w.update()
    return colors


def label(text: str, name: str = "", rich: bool = False) -> Any:
    w = QtWidgets.QLabel(text)
    w.setTextFormat(QtCore.Qt.RichText if rich else QtCore.Qt.PlainText)
    w.setWordWrap(True)
    if name:
        w.setObjectName(name)
    return w


def button(text: str, clicked: Callable[..., Any], main: bool = False) -> Any:
    b = QtWidgets.QPushButton(text)
    b.setObjectName("main" if main else "pill")
    b.setAutoDefault(False)
    b.setDefault(main)
    b.clicked.connect(lambda *_: clicked())
    return b


class Switch(QtWidgets.QCheckBox):
    """A check box drawn as a switch."""

    def __init__(self, name: str = "") -> None:
        super().__init__()
        self.colors = look.theme()
        self.setAccessibleName(name)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setFixedSize(38, 24)

    def sizeHint(self) -> QtCore.QSize:  # noqa: N802 (Qt API)
        return QtCore.QSize(38, 24)

    def hitButton(self, pos: QtCore.QPoint) -> bool:  # noqa: N802 (Qt API)
        return self.rect().contains(pos)

    def paintEvent(self, _e: Any) -> None:  # noqa: N802 (Qt API)
        t, on = self.colors, self.isChecked()
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        track = QtCore.QRectF(2, 3, 34, 18)
        p.setPen(QtGui.QPen(QtGui.QColor(t["link"]), 1.6) if self.hasFocus() else QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(t["accent"] if on else t["off"]))
        p.drawRoundedRect(track, 9, 9)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor("#ffffff"))
        p.drawEllipse(QtCore.QRectF(20 if on else 4, 5, 14, 14))
        p.end()


class Card(QtWidgets.QFrame):
    """A group of settings: what it is and what it does on the left, the control on the right."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        self.lay = QtWidgets.QVBoxLayout(self)
        self.lay.setContentsMargins(16, 4, 16, 4)
        self.lay.setSpacing(0)
        self.rows: list[Any] = []

    def row(self, title: str, control: Any = None, help_text: str = "", wide: bool = False) -> Any:
        """wide: the control gets its own line below the text."""
        box = QtWidgets.QFrame()
        box.setObjectName("row" if self.rows else "firstRow")
        lay = QtWidgets.QVBoxLayout(box) if wide else QtWidgets.QHBoxLayout(box)
        lay.setContentsMargins(0, 10, 0, 10)
        lay.setSpacing(6 if wide else 16)
        words = QtWidgets.QVBoxLayout()
        words.setSpacing(2)
        if title:
            name = label(title)
            words.addWidget(name)
            if isinstance(control, QtWidgets.QWidget):
                name.setBuddy(control)
                control.setAccessibleName(title)
        if help_text:
            words.addWidget(label(help_text, "muted"))
            if isinstance(control, QtWidgets.QWidget):
                control.setAccessibleDescription(help_text)
        lay.addLayout(words, 0 if wide else 1)
        if isinstance(control, QtWidgets.QLayout):
            lay.addLayout(control)
        elif control is not None:
            if wide:
                lay.addWidget(control)
            else:
                lay.addWidget(control, 0, QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self.lay.addWidget(box)
        self.rows.append(box)
        return box


def scrolled(content: Any) -> Any:
    area = QtWidgets.QScrollArea()
    area.setObjectName("page")
    area.setWidgetResizable(True)
    area.setFrameShape(QtWidgets.QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
    content.setObjectName("pageContent")
    area.setWidget(content)
    return area


def column(*cards: Any) -> Any:
    """Cards and headings below each other, at the top of the page."""
    w = QtWidgets.QWidget()
    lay = QtWidgets.QVBoxLayout(w)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(8)
    for c in cards:
        lay.addWidget(c)
    lay.addStretch(1)
    return w


class NoWheel(QtCore.QObject):
    """Scrolling a page must not change the number under the mouse."""

    def eventFilter(self, w: Any, e: Any) -> bool:  # noqa: N802 (Qt API)
        if e.type() == QtCore.QEvent.Wheel and not w.hasFocus():
            e.ignore()
            return True
        return False


def guard_wheel(root: Any) -> None:
    keep = NoWheel(root)
    for kind in (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox):
        for w in root.findChildren(kind):
            w.setFocusPolicy(QtCore.Qt.StrongFocus)
            w.installEventFilter(keep)


class Window(QtWidgets.QDialog):
    """A window in the chat's look. Never modal: that would stop the bridge."""

    fits = False                       # True: as high as its text needs (windows without a scrolled page)

    def __init__(self, title: str, parent: Any = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(False)
        self.colors = look.theme()

    def showEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        self.colors = dress(self)
        super().showEvent(e)
        self.fit()

    def fit(self) -> None:
        """Wrapped text needs its real height; Qt's own guess cuts the last line off."""
        lay = self.layout()
        if self.fits and lay is not None:
            lay.invalidate()
            lay.activate()
            need = lay.totalHeightForWidth(self.width()) if lay.hasHeightForWidth() else lay.totalSizeHint().height()
            self.setMinimumHeight(need)
            self.resize(self.width(), need)


def _small(title: str, text: str, parent: Any) -> tuple[Any, Any, Any]:
    dlg = Window(title, parent)
    dlg.fits = True
    dlg.setMinimumWidth(420)
    lay = QtWidgets.QVBoxLayout(dlg)
    lay.setContentsMargins(20, 18, 20, 16)
    lay.setSpacing(10)
    lay.addWidget(label(title, "title"))
    lay.addWidget(label(text))
    row = QtWidgets.QHBoxLayout()
    row.addStretch(1)
    _open.append(dlg)

    def gone(*_: Any) -> None:
        if dlg in _open:
            _open.remove(dlg)
        dlg.deleteLater()

    dlg.finished.connect(gone)
    return dlg, lay, row


def _start(dlg: Any) -> Any:
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()
    return dlg


def tell(title: str, text: str, parent: Any = None) -> Any:
    dlg, lay, row = _small(title, text, parent)
    row.addWidget(button("OK", dlg.accept, main=True))
    lay.addLayout(row)
    return _start(dlg)


def confirm(title: str, text: str, yes: str, then: Callable[[], Any], parent: Any = None) -> Any:
    """Ask before something that cannot be undone; `yes` names what happens. Enter means Cancel."""
    dlg, lay, row = _small(title, text, parent)
    cancel = button("Cancel", dlg.reject)
    go = button(yes, dlg.accept)
    go.setObjectName("danger")
    row.addWidget(cancel)
    row.addWidget(go)
    lay.addLayout(row)
    dlg.accepted.connect(then)
    _start(dlg)
    cancel.setDefault(True)
    cancel.setFocus()
    return dlg


def ask_text(title: str, text: str, then: Callable[[str], Any], value: str = "", yes: str = "Save",
             secret: bool = False, otherwise: Callable[[], Any] | None = None, parent: Any = None) -> Any:
    """One line of text; `then` gets it, unless it is empty or the user cancels."""
    dlg, lay, row = _small(title, text, parent)
    dlg.field = QtWidgets.QLineEdit(value)
    dlg.field.setAccessibleName(title)
    if secret:
        dlg.field.setEchoMode(QtWidgets.QLineEdit.Password)
    lay.addWidget(dlg.field)
    row.addWidget(button("Cancel", dlg.reject))
    ok = button(yes, dlg.accept, main=True)
    ok.setEnabled(bool(value.strip()))
    dlg.field.textChanged.connect(lambda t: ok.setEnabled(bool(t.strip())))
    row.addWidget(ok)
    lay.addLayout(row)
    dlg.accepted.connect(lambda: then(dlg.field.text().strip()))
    if otherwise is not None:
        dlg.rejected.connect(otherwise)
    _start(dlg)
    dlg.field.setFocus()
    dlg.field.selectAll()
    return dlg
