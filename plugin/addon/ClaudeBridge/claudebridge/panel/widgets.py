"""The small Qt pieces of the chat panel: document watcher, conversation rows, input box and chat view."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

from PySide import QtCore, QtGui, QtWidgets

from . import icons, look
from .common import (
    doc_key,
)

if TYPE_CHECKING:
    from .dock import ChatPanel


class _ActiveDocWatcher:
    """Switch the panel's conversation when the user activates another document."""

    def __init__(self, panel: ChatPanel) -> None:
        self.panel = panel

    def slotActivateDocument(self, doc: Any) -> None:  # noqa: N802 (FreeCAD API)
        QtCore.QTimer.singleShot(0, self.panel.switch_document)

    def slotDeletedDocument(self, doc: Any) -> None:  # noqa: N802
        self._forget(doc.Name)
        QtCore.QTimer.singleShot(0, self.panel.switch_document)

    def _forget(self, name: str) -> None:
        """The next document with this name ("Unnamed", mostly) is another one."""
        self.panel.doc_keys.pop(name, None)
        self.panel.created_in_turn.discard(name)

    def slotCreatedDocument(self, doc: Any) -> None:  # noqa: N802
        self._forget(doc.Name)
        if self.panel._working():             # Claude made it: the conversation follows into it
            self.panel.created_in_turn.add(doc.Name)

    def slotFinishSaveDocument(self, doc: Any, filename: str) -> None:  # noqa: N802
        # saveCopy (the bridge's safety copies, snapshots) reports a save too, but the document keeps its file
        if os.path.normcase(os.path.abspath(doc.FileName or "")) == os.path.normcase(os.path.abspath(filename)):
            self.panel.on_document_saved(doc, filename)

    def slotRelabelDocument(self, doc: Any) -> None:  # noqa: N802
        self.panel.store.set_label(doc_key(doc), doc.Label)


SUBTITLE_ROLE = QtCore.Qt.UserRole + 1
ROW_ROLE = QtCore.Qt.UserRole + 2          # (kind, current, folded, part, last) of a chat_tree.Row


def two_lines(text: str, font: Any, width: int) -> list[str]:
    """A title on at most two lines, the second one shortened if there is more."""
    layout = QtGui.QTextLayout(text, font)
    layout.beginLayout()
    line = layout.createLine()
    line.setLineWidth(max(20, width))
    end = line.textLength()
    layout.endLayout()
    first, rest = text[:end].rstrip(), text[end:].strip()
    if not rest:
        return [first]
    return [first, QtGui.QFontMetrics(font).elidedText(rest, QtCore.Qt.ElideRight, max(20, width))]


class _ConversationDelegate(QtWidgets.QStyledItemDelegate):
    """Models as headings, their chats below them, sub chats on a tree line below their main chat."""

    colors: dict[str, str] = look.theme()
    LEFT = {"chat": 44, "sub": 66}             # where a row's text starts

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self.pictures: dict[tuple[str, str, int], Any] = {}

    def _icon(self, painter: QtGui.QPainter, name: str, color: str, x: int, y: int, size: int) -> None:
        if not icons.available():
            return
        key = (name, color, size)
        if key not in self.pictures:
            self.pictures[key] = icons.pixmap(name, color, size)
        painter.drawPixmap(x, y, self.pictures[key])

    @staticmethod
    def _fonts(option: Any) -> tuple[Any, Any, Any]:
        font, small = QtGui.QFont(option.font), QtGui.QFont(option.font)
        small.setPointSizeF(max(7.0, font.pointSizeF() * 0.85))
        bold = QtGui.QFont(font)
        bold.setBold(True)
        return font, small, bold

    def paint(self, painter: QtGui.QPainter, option: Any, index: Any) -> None:  # noqa: N802 (Qt API)
        if not painter.isActive():
            return      # repainting while FreeCAD loads a document (its progress bar runs the event loop) crashes
        kind, current, folded, part, last = index.data(ROW_ROLE) or ("section", False, False, False, False)
        text, sub = str(index.data(QtCore.Qt.DisplayRole) or ""), str(index.data(SUBTITLE_ROLE) or "")
        font, small, bold = self._fonts(option)
        fm, sfm, c, box = QtGui.QFontMetrics(font), QtGui.QFontMetrics(small), self.colors, option.rect
        hovered = bool(option.state & QtWidgets.QStyle.State_MouseOver)
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        if kind == "section":
            painter.setFont(small)
            painter.setPen(QtGui.QColor(c["muted"]))
            painter.drawText(box.x() + 6, box.bottom() - 5 - sfm.descent(),
                             sfm.elidedText(text, QtCore.Qt.ElideRight, box.width() - 12))
            painter.restore()
            return
        left = box.x() + (2 if kind == "model" else 16 if kind == "chat" else 40)
        row = QtCore.QRect(left, box.y() + 1, box.right() - 3 - left, box.height() - 2)
        if (current and kind != "model") or hovered:
            fill = QtGui.QColor(c["hover"])
            if not (current and kind != "model"):
                fill.setAlphaF(0.55)
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(row, 7, 7)
        if kind == "model":
            mid = box.center().y()
            self._icon(painter, "right" if folded else "down", c["muted"], box.x() + 4, mid - 6, 13)
            self._icon(painter, "print", c["accent"] if current else c["muted"], box.x() + 20, mid - 8, 17)
            base = mid + (fm.ascent() - fm.descent()) // 2 + 1
            room = box.width() - 42 - 10
            if sub:
                painter.setFont(small)
                painter.setPen(QtGui.QColor(c["muted"]))
                wide = sfm.horizontalAdvance(sub)
                painter.drawText(box.right() - 8 - wide, base, sub)
                room -= wide + 8
            title = font if folded else bold
            painter.setFont(title)
            painter.setPen(QtGui.QColor(c["muted"] if folded else c["text"]))
            painter.drawText(box.x() + 42, base,
                             QtGui.QFontMetrics(title).elidedText(text, QtCore.Qt.ElideRight, room))
            painter.restore()
            return
        top = box.y() + 6
        if kind == "sub":                                      # on a tree line that ends at the last one
            painter.setPen(QtGui.QPen(QtGui.QColor(c["line"]), 1.5))
            x, y = box.x() + 28, top + fm.height() // 2
            painter.drawLine(x, box.y(), x, y if last else box.bottom() + 1)
            painter.drawLine(x, y, x + 9, y)
        self._icon(painter, "print" if kind == "sub" and part else "chat", c["accent"] if current else c["muted"],
                   left + 6, top + (fm.height() - 15) // 2, 15)
        x = box.x() + self.LEFT[kind]
        width = box.right() - 10 - x
        painter.setFont(font)
        painter.setPen(QtGui.QColor(c["text"]))
        y = top + fm.ascent()
        for line in two_lines(text, font, width):
            painter.drawText(x, y, line)
            y += fm.height()
        painter.setFont(small)
        painter.setPen(QtGui.QColor(c["muted"]))
        painter.drawText(x, y - fm.ascent() + sfm.ascent() + 2, sfm.elidedText(sub, QtCore.Qt.ElideRight, width))
        painter.restore()

    def sizeHint(self, option: Any, index: Any) -> QtCore.QSize:  # noqa: N802 (Qt API)
        kind = (index.data(ROW_ROLE) or ("section",))[0]
        font, small, _bold = self._fonts(option)
        fm, sfm = QtGui.QFontMetrics(font), QtGui.QFontMetrics(small)
        view = self.parent()
        width = view.viewport().width() if view is not None else option.rect.width()
        if kind == "section":
            return QtCore.QSize(width, sfm.height() + 18)
        if kind == "model":
            return QtCore.QSize(width, fm.height() + 14)
        text = str(index.data(QtCore.Qt.DisplayRole) or "")
        lines = len(two_lines(text, font, width - 11 - self.LEFT[kind]))
        return QtCore.QSize(width, fm.height() * lines + sfm.height() + 14)


def _from_tree(source: Any) -> bool:
    return isinstance(source, QtWidgets.QTreeWidget)


def _accepts(mime: Any, source: Any) -> bool:
    return bool(mime.hasUrls() or mime.hasImage() or _from_tree(source))


class _DropMixin:
    """Files, pictures and FreeCAD objects dropped on a widget go to the panel (as a copy, never a move:
    a move would make FreeCAD's tree remove the dragged rows)."""

    dropped: Any

    def dragEnterEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        if _accepts(e.mimeData(), e.source()):
            e.setDropAction(QtCore.Qt.CopyAction)
            e.accept()
        else:
            super().dragEnterEvent(e)  # type: ignore[misc]

    def dragMoveEvent(self, e: Any) -> None:  # noqa: N802
        if _accepts(e.mimeData(), e.source()):
            e.setDropAction(QtCore.Qt.CopyAction)
            e.accept()
        else:
            super().dragMoveEvent(e)  # type: ignore[misc]

    def dropEvent(self, e: Any) -> None:  # noqa: N802
        if _accepts(e.mimeData(), e.source()):
            e.setDropAction(QtCore.Qt.CopyAction)
            e.accept()
            self.dropped.emit(e.mimeData(), e.source())
        else:
            super().dropEvent(e)  # type: ignore[misc]


class _Input(_DropMixin, QtWidgets.QPlainTextEdit):
    submitted = QtCore.Signal()
    escaped = QtCore.Signal()
    dropped = QtCore.Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)
        self.completer: QtWidgets.QCompleter | None = None
        self.document().documentLayout().documentSizeChanged.connect(lambda *_: self._grow())
        self._grow()

    def _grow(self) -> None:
        """As high as the text, from two to nine lines."""
        lines = max(2, min(9, round(self.document().size().height())))
        height = lines * self.fontMetrics().lineSpacing() + 10
        if height != self.maximumHeight():
            self.setFixedHeight(height)

    def set_commands(self, commands: list[tuple[str, str]]) -> None:
        """Slash commands for completion: (name, description)."""
        model = QtGui.QStandardItemModel(self)
        for name, desc in commands:
            item = QtGui.QStandardItem(f"/{name}" + (f"  — {desc}" if desc else ""))
            item.setToolTip(desc)
            model.appendRow(item)
        c = QtWidgets.QCompleter(model, self)
        c.setWidget(self)
        c.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
        c.setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        c.setMaxVisibleItems(12)
        c.activated.connect(self._complete)
        self.completer = c

    def _complete(self, text: str) -> None:
        self.setPlainText(str(text).split("  — ")[0] + " ")
        cur = self.textCursor()
        cur.movePosition(QtGui.QTextCursor.End)
        self.setTextCursor(cur)

    def keyPressEvent(self, e: QtGui.QKeyEvent) -> None:  # noqa: N802 (Qt API)
        c = self.completer
        if c and c.popup().isVisible() and e.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter, QtCore.Qt.Key_Tab,
                                                        QtCore.Qt.Key_Escape, QtCore.Qt.Key_Backtab):
            e.ignore()
            return
        if e.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter) and not (e.modifiers() & QtCore.Qt.ShiftModifier):
            self.submitted.emit()
            return
        if e.key() == QtCore.Qt.Key_Escape:
            self.escaped.emit()
        super().keyPressEvent(e)
        text = self.toPlainText()
        if c and text.startswith("/") and not any(ch.isspace() for ch in text):
            c.setCompletionPrefix(text)
            if c.completionCount():
                rect = self.cursorRect()
                rect.setWidth(max(300, c.popup().sizeHintForColumn(0) + 24))
                c.complete(rect)
                return
        if c:
            c.popup().hide()

    def canInsertFromMimeData(self, mime: Any) -> bool:  # noqa: N802 (Qt API)
        return bool(mime.hasUrls() or mime.hasImage() or super().canInsertFromMimeData(mime))

    def insertFromMimeData(self, mime: Any) -> None:  # noqa: N802 (Qt API)
        if mime.hasUrls() or mime.hasImage():           # pasted pictures and files
            self.dropped.emit(mime, None)
            return
        super().insertFromMimeData(mime)
