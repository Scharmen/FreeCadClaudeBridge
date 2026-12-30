"""The conversation on screen: one widget per entry of the chat log, newest at the bottom.

Only the last entries of a long chat become widgets; "Show earlier messages" brings in more."""

from __future__ import annotations

import html
import os
import re
import time
from collections.abc import Callable
from typing import Any

from PySide import QtCore, QtGui, QtWidgets

from . import chatlog, icons, look, menus
from .tips import button_tip
from .widgets import _DropMixin

PAGE = 60               # entries drawn when a chat is opened, and added by "Show earlier messages"
MOST = 180              # more widgets than this: a new message lets the oldest ones go
COLUMN = 780            # the text gets no wider than this, also in a big window
RADIUS = 10
SIGNS = {"✓": "ok", "✗": "error", "▲": "warn"}       # signs in Claude's text and their colours
_NUMBER = re.compile(r"^[~≈<>≤≥±+−-]?\s?\d[\d.,\s]*(?:\s?(?:[×x]\s?\d[\d.,]*\s?)*[^\s\d]{0,4})?$")


def drag_picture(source: Any, path: str) -> None:
    mime = QtCore.QMimeData()
    mime.setUrls([QtCore.QUrl.fromLocalFile(path)])
    mime.setImageData(QtGui.QImage(path))
    drag = QtGui.QDrag(source)
    drag.setMimeData(mime)
    pix = QtGui.QPixmap(path)
    if not pix.isNull():
        drag.setPixmap(pix.scaledToWidth(min(160, pix.width())))
    drag.exec(QtCore.Qt.CopyAction)


def _is_code(block: Any) -> bool:
    fmt = block.blockFormat()
    return bool(fmt.hasProperty(QtGui.QTextFormat.BlockCodeFence) or fmt.nonBreakableLines())


class Text(QtWidgets.QTextBrowser):
    """A piece of rich text that is as high as its content, so the whole chat scrolls as one page."""

    def __init__(self, view: ChatView) -> None:
        super().__init__()
        self.view = view
        self.markdown = ""
        self._press: QtCore.QPoint | None = None
        self.setObjectName("chatText")
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.setOpenLinks(False)
        self.setAcceptDrops(False)                      # drops go to the chat view
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.document().setDocumentMargin(0)
        self.document().setDefaultStyleSheet(f"a {{ color: {view.theme['link']}; text-decoration: none; }}")
        self.anchorClicked.connect(view.anchorClicked)

    def minimumSizeHint(self) -> QtCore.QSize:  # noqa: N802 (Qt API)
        return QtCore.QSize(40, 10)

    def show_html(self, fragment: str) -> None:
        self.setHtml(look.paint(fragment, self.view.theme))
        self.fit()

    def loadResource(self, kind: int, url: QtCore.QUrl) -> Any:  # noqa: N802 (Qt API)
        """The icons inside a text: icon:<name>:<colour>."""
        if url.scheme() == "icon":
            name, _, color = url.toString()[5:].partition(":")
            if name in icons.STROKES and icons.available():
                return icons.pixmap(name, color, 15, max(2.0, self.devicePixelRatioF()))
            return QtGui.QPixmap(1, 1)
        return super().loadResource(kind, url)

    def show_markdown(self, md: str) -> None:
        self.markdown = md
        doc = self.document()
        if hasattr(doc, "setMarkdown"):
            doc.setMarkdown(look.markdown_for_qt(look.calm(md)))
            self._tidy()
        else:
            self.setPlainText(md)
        self.fit()

    def fit(self) -> None:
        width = self.viewport().width()
        if width < 20:
            return
        self.document().setTextWidth(width)
        height = max(1, int(self.document().size().height() + 0.99))
        if height != self.height():
            self.setFixedHeight(height)

    def resizeEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(e)
        if e.size().width() != e.oldSize().width():
            self.fit()

    def wheelEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        e.ignore()                                      # the page scrolls, not this piece of it

    def _tidy(self) -> None:
        """Qt draws Markdown with huge headings, tight lines and bare tables: bring it to the chat's look."""
        t, doc = self.view.theme, self.document()
        base = self.font().pointSizeF()
        doc.setIndentWidth(20)
        cur = QtGui.QTextCursor(doc)
        cur.beginEditBlock()
        tables: list[Any] = []
        codes: list[list[int]] = []                     # first and last position of each piece of code
        block = doc.begin()
        while block.isValid():
            cur.setPosition(block.position())
            table = cur.currentTable()
            fmt = block.blockFormat()
            level = fmt.headingLevel()
            code = _is_code(block)
            fmt.setNonBreakableLines(False)             # long lines of code wrap instead of being cut off
            if table is None:
                fmt.setLineHeight(115 if code else 135, 1)      # 1: proportional
                if block.textList() is not None:
                    fmt.setBottomMargin(1)
                elif not code:
                    fmt.setTopMargin(12 if level and block.position() else 0)
                    fmt.setBottomMargin(5 if level else 9)
            elif all(x.firstPosition() != table.firstPosition() for x in tables):
                tables.append(table)
            if code and table is None:
                fmt.setBottomMargin(0)
                if codes and codes[-1][1] == block.position() - 1:
                    codes[-1][1] = block.position() + block.length() - 1
                else:
                    codes.append([block.position(), block.position() + block.length() - 1])
            cur.setBlockFormat(fmt)
            if level:
                cur.movePosition(QtGui.QTextCursor.EndOfBlock, QtGui.QTextCursor.KeepAnchor)
                char = QtGui.QTextCharFormat()
                char.setProperty(QtGui.QTextFormat.FontSizeAdjustment, 0)
                char.setFontPointSize(base * {1: 1.25, 2: 1.15}.get(level, 1.05))
                char.setFontWeight(QtGui.QFont.Bold)
                cur.mergeCharFormat(char)
            it = block.begin()
            pieces = []
            while not it.atEnd():
                piece = it.fragment()
                if piece.isValid():
                    pieces.append((piece.position(), piece.text(), piece.charFormat()))
                it += 1
            for start, text, old in pieces:
                char = QtGui.QTextCharFormat()
                if old.isAnchor():
                    char.setForeground(QtGui.QColor(t["link"]))
                elif old.fontFixedPitch() and not code:
                    char.setBackground(QtGui.QColor(t["bubble"]))
                    char.setFontPointSize(base * 0.94)
                else:
                    for k, sign in enumerate(text):       # status signs, coloured
                        if sign in SIGNS:
                            one = QtGui.QTextCharFormat()
                            one.setForeground(QtGui.QColor(t[SIGNS[sign]]))
                            one.setFontWeight(QtGui.QFont.Bold)
                            cur.setPosition(start + k)
                            cur.setPosition(start + k + 1, QtGui.QTextCursor.KeepAnchor)
                            cur.mergeCharFormat(one)
                    continue
                cur.setPosition(start)
                cur.setPosition(start + len(text), QtGui.QTextCursor.KeepAnchor)
                cur.mergeCharFormat(char)
            block = block.next()
        for table in tables:
            self._tidy_table(table, t)
        for first, last in reversed(codes):             # from the end, so that the positions before it stay right
            box = QtGui.QTextFrameFormat()
            box.setBackground(QtGui.QColor(t["bubble"]))
            box.setPadding(9)
            box.setTopMargin(2)
            box.setBottomMargin(10)
            cur.setPosition(first)
            cur.setPosition(last, QtGui.QTextCursor.KeepAnchor)
            made = cur.insertFrame(box)
            for beside in (made.firstPosition() - 1, made.lastPosition() + 1):
                near = doc.findBlock(beside)            # Qt needs an empty line around a box; keep it out of sight
                if near.isValid() and near.length() == 1:
                    thin = near.blockFormat()
                    thin.setLineHeight(1, 2)            # 2: fixed height
                    thin.setTopMargin(0)
                    thin.setBottomMargin(0)
                    cur.setPosition(near.position())
                    cur.setBlockFormat(thin)
        cur.endEditBlock()

    def _tidy_table(self, table: Any, t: dict[str, str]) -> None:
        """Full width, a fine line under every row, a quiet header, numbers aligned on the right."""
        fmt = table.format()
        fmt.setBorder(0)
        fmt.setCellSpacing(0)
        fmt.setCellPadding(0)
        fmt.setTopMargin(4)
        fmt.setBottomMargin(6)
        fmt.setWidth(QtGui.QTextLength(QtGui.QTextLength.PercentageLength, 100))
        table.setFormat(fmt)
        rows, columns = table.rows(), table.columns()
        for c in range(columns):
            texts = [self._cell_text(table.cellAt(r, c)) for r in range(1, rows)]
            filled = [x for x in texts if x and x not in ("–", "-", "—")]
            numbers = c > 0 and bool(filled) and all(_NUMBER.match(x) for x in filled)
            for r in range(rows):
                cell = table.cellAt(r, c)
                cf = cell.format().toTableCellFormat()
                cf.setTopPadding(6)
                cf.setBottomPadding(6)
                cf.setLeftPadding(0 if c == 0 else 10)
                cf.setRightPadding(0 if c == columns - 1 else 10)
                cf.setBottomBorder(1)
                cf.setBottomBorderStyle(QtGui.QTextFrameFormat.BorderStyle_Solid)
                cf.setBottomBorderBrush(QtGui.QBrush(QtGui.QColor(t["muted"] if r == 0 else t["table_line"])))
                cell.setFormat(cf)
                cur = cell.firstCursorPosition()
                cur.setPosition(cell.lastCursorPosition().position(), QtGui.QTextCursor.KeepAnchor)
                if r == 0:
                    head = QtGui.QTextCharFormat()
                    head.setForeground(QtGui.QColor(t["muted"]))
                    head.setFontWeight(QtGui.QFont.DemiBold)
                    head.setFontPointSize(self.font().pointSizeF() * 0.92)
                    cur.mergeCharFormat(head)
                if numbers:
                    block = cur.blockFormat()
                    block.setAlignment(QtCore.Qt.AlignRight)
                    cur.mergeBlockFormat(block)

    @staticmethod
    def _cell_text(cell: Any) -> str:
        cur = cell.firstCursorPosition()
        cur.setPosition(cell.lastCursorPosition().position(), QtGui.QTextCursor.KeepAnchor)
        return cur.selectedText().strip()

    # ----- hover texts, dragging pictures out, copying

    def _formats_at(self, pos: QtCore.QPoint) -> list[Any]:
        hit = self.cursorForPosition(pos).position()
        out = []
        for p in (hit + 1, hit):
            cur = QtGui.QTextCursor(self.document())
            cur.setPosition(max(0, min(p, self.document().characterCount() - 1)))
            out.append(cur.charFormat())
        return out

    def viewportEvent(self, e: Any) -> bool:  # noqa: N802 (Qt API)
        if e.type() == QtCore.QEvent.ToolTip:
            tip = next((f.toolTip() for f in self._formats_at(e.pos()) if f.toolTip()), "")
            if tip:
                QtWidgets.QToolTip.showText(e.globalPos(), tip, self.viewport())
            else:
                QtWidgets.QToolTip.hideText()
                e.ignore()
            return True
        return super().viewportEvent(e)

    def mousePressEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        self._press = e.position().toPoint() if e.button() == QtCore.Qt.LeftButton else None
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        if self._press is not None and (e.buttons() & QtCore.Qt.LeftButton) and \
                (e.position().toPoint() - self._press).manhattanLength() > QtWidgets.QApplication.startDragDistance():
            for fmt in self._formats_at(self._press):
                path = QtCore.QUrl(fmt.toImageFormat().name()).toLocalFile() if fmt.isImageFormat() else ""
                if path and os.path.isfile(path):
                    self._press = None
                    drag_picture(self, path)
                    return
        super().mouseMoveEvent(e)

    def contextMenuEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        menu = self.createStandardContextMenu(e.pos())
        menu.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        menu.addSeparator()
        clip = QtWidgets.QApplication.clipboard()
        if self.markdown:
            menu.addAction("Copy this answer").triggered.connect(lambda: clip.setText(self.markdown))
        menu.addAction("Copy the whole chat").triggered.connect(lambda: clip.setText(self.view.toPlainText()))
        menus.dress(menus.round_off(menu), self.view.theme)
        menu.popup(e.globalPos())


class Flow(QtWidgets.QWidget):
    """Buttons in a row that go on in the next line when there is no room."""

    def __init__(self, widgets: list[Any], gap: int = 6) -> None:
        super().__init__()
        self.widgets, self.gap = widgets, gap
        for w in widgets:
            w.setParent(self)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)

    def _place(self) -> None:
        x = y = row = 0
        for w in self.widgets:
            size = w.sizeHint()
            wide = min(size.width(), max(40, self.width()))
            if x and x + wide > self.width():
                x, y, row = 0, y + row + self.gap, 0
            w.setGeometry(x, y, wide, size.height())
            x, row = x + wide + self.gap, max(row, size.height())
        if y + row != self.height():
            self.setFixedHeight(max(1, y + row))

    def resizeEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(e)
        self._place()

    def showEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        super().showEvent(e)
        self._place()


class Picture(QtWidgets.QLabel):
    """A picture with round corners that follows the width of the chat. A click opens it, dragging copies it."""

    def __init__(self, view: ChatView, path: str, label: str) -> None:
        super().__init__()
        self.view, self.path = view, path
        self.image = QtGui.QImage(path)
        self._press: QtCore.QPoint | None = None
        self.setToolTip(f"{label}\n{path}\nClick to open".strip())
        if self.image.isNull():
            self.setObjectName("muted")
            self.setText("(picture no longer there)")
        else:
            self.setCursor(QtCore.Qt.PointingHandCursor)

    def show_width(self, width: int) -> None:
        if self.image.isNull() or width < 20:
            return
        width = min(width, self.image.width())
        height = max(1, round(self.image.height() * width / self.image.width()))
        if self.size() == QtCore.QSize(width, height) and not self.pixmap().isNull():
            return
        ratio = max(1.0, self.devicePixelRatioF())
        big = QtCore.QSize(max(1, round(width * ratio)), max(1, round(height * ratio)))
        scaled = self.image.scaled(big, QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation)
        pix = QtGui.QPixmap(big)
        pix.fill(QtCore.Qt.transparent)
        painter = QtGui.QPainter(pix)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        shape = QtGui.QPainterPath()
        shape.addRoundedRect(QtCore.QRectF(0.5, 0.5, big.width() - 1, big.height() - 1), RADIUS * ratio, RADIUS * ratio)
        painter.setClipPath(shape)
        painter.drawImage(0, 0, scaled)
        painter.setClipping(False)
        painter.setPen(QtGui.QPen(QtGui.QColor(self.view.theme["line"]), ratio))
        painter.drawPath(shape)
        painter.end()
        pix.setDevicePixelRatio(ratio)
        self.setPixmap(pix)
        self.setFixedSize(width, height)

    def mousePressEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        self._press = e.position().toPoint() if e.button() == QtCore.Qt.LeftButton else None

    def mouseMoveEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        if self._press is not None and not self.image.isNull() and (
                e.position().toPoint() - self._press).manhattanLength() > QtWidgets.QApplication.startDragDistance():
            self._press = None
            drag_picture(self, self.path)

    def mouseReleaseEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        if self._press is not None and not self.image.isNull():
            self._press = None
            self.view.open_link("open:" + self.path)


class Entry(QtWidgets.QWidget):
    """One entry of the log. show() draws it (again) from its data."""

    def __init__(self, view: ChatView, item: dict[str, Any]) -> None:
        super().__init__()
        self.view, self.item = view, item
        self.lay = QtWidgets.QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(6)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.draw()

    def draw(self) -> None:
        raise NotImplementedError

    def minimumSizeHint(self) -> QtCore.QSize:  # noqa: N802 (Qt API)
        """Pictures and bubbles have a fixed width of their own: without this the chat could never get narrower."""
        return QtCore.QSize(40, super().minimumSizeHint().height())

    def _empty(self, lay: Any = None) -> None:
        lay = self.lay if lay is None else lay
        while lay.count():
            w = lay.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()

    def _text(self, fragment: str) -> Text:
        text = Text(self.view)
        text.show_html(fragment)
        return text

    def _frame(self, name: str, margins: tuple[int, int, int, int]) -> tuple[Any, Any]:
        frame = QtWidgets.QFrame()
        frame.setObjectName(name)
        lay = QtWidgets.QVBoxLayout(frame)
        lay.setContentsMargins(*margins)
        lay.setSpacing(8)
        return frame, lay

    def _buttons(self, items: list[list[str]], tips: dict[str, str] | None = None) -> Flow:
        out = []
        for label, href, kind in items:
            btn = QtWidgets.QPushButton(label)
            btn.setObjectName("main" if kind == "allow" else "pill")
            btn.setToolTip((tips or {}).get(href) or button_tip(label, href))
            btn.setCursor(QtCore.Qt.PointingHandCursor)
            # after the click is over: the answer may redraw this entry and delete the button
            btn.clicked.connect(lambda _=False, h=href: QtCore.QTimer.singleShot(0, lambda: self.view.open_link(h)))
            out.append(btn)
        return Flow(out)


class UserEntry(Entry):
    def draw(self) -> None:
        self._empty()
        row = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(row)
        h.setContentsMargins(0, 4, 0, 4)
        h.addStretch(1)
        self.bubble, lay = self._frame("bubble", (13, 9, 13, 9))
        self.text = self._text(html.escape(self.item["text"]).replace("\n", "<br>"))
        if self.item["text"]:
            lay.addWidget(self.text)
        pictures = []
        for path in self.item.get("pictures") or []:
            picture = Picture(self.view, path, os.path.basename(path))
            picture.show_width(120)
            pictures.append(picture)
        if pictures:
            lay.addWidget(Flow(pictures))
        if self.item.get("files"):
            names = QtWidgets.QLabel(" · ".join(self.item["files"]))
            names.setObjectName("muted")
            names.setTextFormat(QtCore.Qt.PlainText)
            names.setWordWrap(True)
            lay.addWidget(names)
        self.pictures = len(pictures)
        h.addWidget(self.bubble)
        self.lay.addWidget(row)
        self._size()

    def _size(self) -> None:
        """As wide as the text needs, at most 85 % of the chat."""
        doc = self.text.document()
        doc.setTextWidth(-1)
        need = int(doc.idealWidth()) + 30
        if self.pictures:
            need = max(need, 126 * self.pictures + 26)
        if self.item.get("files"):
            need = max(need, 220)
        self.bubble.setFixedWidth(max(60, min(need, int(self.width() * 0.85))))
        self.text.fit()

    def resizeEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(e)
        if e.size().width() != e.oldSize().width():
            self._size()


class ClaudeEntry(Entry):
    def draw(self) -> None:
        if not hasattr(self, "text"):
            self.text = Text(self.view)
            self.lay.addWidget(self.text)
        self.text.show_markdown(self.item["md"])


class StepsEntry(Entry):
    def draw(self) -> None:
        if not hasattr(self, "fold"):
            self.fold = QtWidgets.QPushButton()
            self.fold.setObjectName("fold")
            self.fold.setCursor(QtCore.Qt.PointingHandCursor)
            self.fold.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
            self.fold.clicked.connect(self._toggle)
            self.lay.setSpacing(3)
            self.lay.addWidget(self.fold)
            self.web = Text(self.view)
            self.steps = Text(self.view)
            for part in (self.web, self.steps):
                row = QtWidgets.QHBoxLayout()
                row.setContentsMargins(22, 0, 0, 0)
                row.addWidget(part)
                self.lay.addLayout(row)
        self.headline, failed = chatlog.headline(self.item)
        is_open = bool(self.item.get("open"))
        icons.put(self.fold, "down" if is_open else "right", self.view.theme["muted"], 14)
        self.fold.setToolTip(self.headline + ("\nClick to hide the steps" if is_open else "\nClick to see the steps"))
        self._elide()
        web = chatlog.sources_html(self.item)
        self.web.setVisible(bool(web))
        if web:
            self.web.show_html(web)
        self.steps.setVisible(is_open)
        if is_open:
            self.steps.show_html(chatlog.details(self.item))

    def _toggle(self) -> None:
        self.item["open"] = not self.item.get("open")
        self.view.stick = False                          # stay where the reader is
        self.draw()

    def _elide(self) -> None:
        """Too long: what was done gets shorter, how many steps and failures stay."""
        words, dot, count = self.headline.partition(" · ")
        fm = self.fold.fontMetrics()
        room = max(60, self.width() - 28 - fm.horizontalAdvance(dot + count))
        self.fold.setText(" " + fm.elidedText(words, QtCore.Qt.ElideRight, room) + dot + count)

    def resizeEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(e)
        self._elide()


class NoteEntry(Entry):
    def draw(self) -> None:
        self._empty()
        body = html.escape(self.item["text"]).replace("\n", "<br>")
        if self.item.get("error"):
            frame, lay = self._frame("problem", (12, 8, 12, 8))
            lay.addWidget(self._text(look.with_icon("warn", look.TOKENS["error"], body)))
            self.lay.addWidget(frame)
        else:
            muted = look.TOKENS["muted"]
            self.lay.addWidget(self._text(look.with_icon("info", muted, f"<font color='{muted}'>{body}</font>")))


class HtmlEntry(Entry):
    def draw(self) -> None:
        self._empty()
        self.lay.addWidget(self._text(self.item["html"]))


class TodosEntry(Entry):
    def draw(self) -> None:
        self._empty()
        frame, lay = self._frame("card", (14, 10, 14, 10))
        lay.addWidget(self._text(chatlog.todo_html(self.item["todos"])))
        self.lay.addWidget(frame)


class ButtonsEntry(Entry):
    def draw(self) -> None:
        self._empty()
        if self.item.get("text"):
            self.lay.addWidget(self._text(f"<font color='{look.TOKENS['muted']}'>{html.escape(self.item['text'])}"
                                          "</font>"))
        self.lay.addWidget(self._buttons(self.item["buttons"], self.item.get("tips")))


class CardEntry(Entry):
    """A question of Claude's: what it wants to do, with the answers as buttons; afterwards what was answered."""

    def draw(self) -> None:
        self._empty()
        frame, lay = self._frame("card", (14, 11, 14, 12))
        title = QtWidgets.QLabel(self.item["title"])
        title.setTextFormat(QtCore.Qt.PlainText)
        title.setWordWrap(True)
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        lay.addWidget(title)
        if self.item["html"]:
            lay.addWidget(self._text(self.item["html"]))
        if self.item.get("done"):
            lay.addWidget(self._text(f"<font color='{look.TOKENS['muted']}'>{html.escape(self.item['done'])}</font>"))
        else:
            for row in self.item["rows"]:
                if row["html"]:
                    lay.addWidget(self._text(row["html"]))
                lay.addWidget(self._buttons(row["buttons"], row.get("tips")))
        self.lay.addWidget(frame)


class PicturesEntry(Entry):
    def draw(self) -> None:
        self._empty()
        row = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        self.shown = []
        for label, path in self.item["pictures"]:
            cell = QtWidgets.QVBoxLayout()
            cell.setSpacing(4)
            picture = Picture(self.view, path, label)
            cell.addWidget(picture)
            if label:
                cell.addWidget(self._small(label))
            cell.addStretch(1)
            h.addLayout(cell)
            self.shown.append(picture)
        h.addStretch(1)
        self.lay.addWidget(row)
        if self.item.get("caption"):
            self.lay.addWidget(self._small(self.item["caption"]))
        self._size()

    def _small(self, text: str) -> Any:
        label = QtWidgets.QLabel(text)
        label.setObjectName("muted")
        label.setTextFormat(QtCore.Qt.PlainText)
        label.setWordWrap(True)
        font = label.font()
        font.setPointSizeF(max(8.0, font.pointSizeF() * 0.88))
        label.setFont(font)
        return label

    def _size(self) -> None:
        n = max(1, len(self.shown))
        room = (self.width() - 8 * (n - 1)) // n
        for picture in self.shown:
            picture.show_width(min(int(self.item.get("width") or 460), room))

    def resizeEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(e)
        if e.size().width() != e.oldSize().width():
            self._size()


ENTRIES: dict[str, Callable[..., Entry]] = {
    "user": UserEntry, "claude": ClaudeEntry, "steps": StepsEntry, "note": NoteEntry, "html": HtmlEntry,
    "old": HtmlEntry, "todos": TodosEntry, "buttons": ButtonsEntry, "card": CardEntry, "pictures": PicturesEntry}


class ChatView(_DropMixin, QtWidgets.QScrollArea):
    anchorClicked = QtCore.Signal(QtCore.QUrl)
    dropped = QtCore.Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("chatView")
        self.theme = look.theme()
        self.log = chatlog.ChatLog()
        self.first = 0                                   # the entry the first widget belongs to
        self.entries: list[Entry] = []
        self.stick = True                                # follow new text, until the user scrolls up
        self._writing: int | None = None
        self._cost = 0.0
        self.setAcceptDrops(True)
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        content = QtWidgets.QWidget()
        content.setObjectName("chatContent")
        outer = QtWidgets.QHBoxLayout(content)
        outer.setContentsMargins(16, 12, 16, 12)
        column = QtWidgets.QWidget()
        column.setObjectName("chatColumn")
        column.setMaximumWidth(COLUMN)
        outer.addStretch(1)
        outer.addWidget(column, 1000)
        outer.addStretch(1)
        self.lay = QtWidgets.QVBoxLayout(column)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(12)
        self.earlier = QtWidgets.QPushButton("Show earlier messages")
        self.earlier.setObjectName("pill")
        self.earlier.clicked.connect(self._show_earlier)
        self.lay.addWidget(self.earlier, 0, QtCore.Qt.AlignHCenter)
        self.lay.addStretch(1)
        self.setWidget(content)
        self.latest = QtWidgets.QToolButton(self)
        self.latest.setObjectName("latest")
        self.latest.setFixedSize(30, 30)
        self.latest.setToolTip("Go to the newest message")
        self.latest.clicked.connect(self.to_end)
        self.latest.hide()
        bar = self.verticalScrollBar()
        bar.rangeChanged.connect(self._grown)
        bar.valueChanged.connect(self._scrolled)
        self.timer = QtCore.QTimer(self)                 # Markdown of the answer being written
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._draw_writing)
        self._rebuild()

    # ----- scrolling

    def _grown(self, _low: int, high: int) -> None:
        if self.stick:
            self.verticalScrollBar().setValue(high)
        self._scrolled(self.verticalScrollBar().value())

    def _scrolled(self, value: int) -> None:
        away = self.verticalScrollBar().maximum() - value
        if self.sender() is not None and not self.verticalScrollBar().signalsBlocked():
            self.stick = away <= 30
        self.latest.setVisible(away > 200)

    def to_end(self) -> None:
        self.stick = True
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def resizeEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(e)
        self.latest.move((self.width() - 30) // 2, self.height() - 42)

    # ----- drawing

    def set_theme(self, theme: dict[str, str]) -> None:
        self.theme = theme
        icons.put(self.latest, "down", theme["muted"], 16)
        self._rebuild(self.first)

    def _make(self, i: int) -> Entry:
        item = self.log.items[i]
        return ENTRIES.get(item["k"], HtmlEntry)(self, item)

    def _rebuild(self, first: int | None = None) -> None:
        for w in self.entries:
            self.lay.removeWidget(w)
            w.hide()
            w.deleteLater()
        n = len(self.log.items)
        self.first = max(0, n - PAGE) if first is None else min(first, n)
        self.entries = []
        for i in range(self.first, n):
            self.entries.append(self._make(i))
            self.lay.insertWidget(self.lay.count() - 1, self.entries[-1])
        self.earlier.setVisible(self.first > 0)

    def _show_earlier(self) -> None:
        bar = self.verticalScrollBar()
        below = bar.maximum() - bar.value()
        start = max(0, self.first - PAGE)
        self.stick = False
        for i in range(self.first - 1, start - 1, -1):
            self.entries.insert(0, self._make(i))
            self.lay.insertWidget(1, self.entries[0])
        self.first = start
        self.earlier.setVisible(start > 0)
        QtCore.QTimer.singleShot(0, lambda: bar.setValue(bar.maximum() - below))    # the same text stays in sight

    def _show(self, i: int) -> None:
        """Draw entry i: a new one at the end, or one that changed."""
        place = i - self.first
        if place == len(self.entries):
            self.entries.append(self._make(i))
            self.lay.insertWidget(self.lay.count() - 1, self.entries[-1])
        elif 0 <= place < len(self.entries):
            self.entries[place].draw()

    def open_link(self, href: str) -> None:
        scheme, _, rest = href.partition(":")
        if scheme in ("open", "restorecopy"):
            rest = bytes(QtCore.QUrl.toPercentEncoding(rest, b"/:\\")).decode()
        self.anchorClicked.emit(QtCore.QUrl(f"{scheme}:{rest}"))

    # ----- what the panel adds

    def add(self, kind: str, **data: Any) -> int:
        if kind == "user":
            self.stick = True
            if len(self.entries) > MOST:
                self._rebuild()
        i = self.log.add(kind, **data)
        self._show(i)
        return i

    def step_start(self, step_id: str, name: str, text: str, detail: str, doing: str) -> None:
        self._show(self.log.step_start(step_id, name, text, detail, doing))

    def step_done(self, step_id: str, ok: bool, seconds: float, error: str) -> None:
        i = self.log.step_done(step_id, ok, seconds, error)
        if i is not None:
            self._show(i)

    def thought(self, seconds: int, idx: int | None) -> None:
        self._show(self.log.thought(seconds, idx))

    def web(self, fragment: str) -> None:
        self._show(self.log.web(fragment))

    def end_steps(self) -> None:
        for i in self.log.end_steps():
            self._show(i)

    def todos(self, items: list[dict[str, Any]]) -> None:
        self._show(self.log.todos(items)[0])

    def open_card(self, card_id: str) -> dict[str, Any] | None:
        """The newest card with this id, if it still has its buttons."""
        item = next((x for x in reversed(self.log.items) if x["k"] == "card" and x["id"] == card_id), None)
        return item if item and not item.get("done") else None

    def change_card(self, card_id: str, **data: Any) -> None:
        item = self.open_card(card_id)
        if item is not None:
            item.update(data)
            self._show(next(i for i, x in enumerate(self.log.items) if x is item))

    def close_card(self, card_id: str, answer: str) -> None:
        for i in range(len(self.log.items) - 1, -1, -1):
            item = self.log.items[i]
            if item["k"] == "card" and item["id"] == card_id:
                item["done"] = answer
                self._show(i)
                return

    # ----- the answer while it is written

    def write(self, text: str) -> None:
        if self._writing is None:
            self._writing = self.add("claude", md="")
        self.log.items[self._writing]["md"] += text
        if not self.timer.isActive():                    # a long answer is redrawn less often
            self.timer.start(int(max(80, min(1500, self._cost * 6000))))

    def _draw_writing(self) -> None:
        if self._writing is not None:
            t0 = time.time()
            self._show(self._writing)
            self._cost = time.time() - t0

    def end_writing(self) -> None:
        if self._writing is not None:
            self.timer.stop()
            self._draw_writing()
            self._writing, self._cost = None, 0.0

    # ----- loading and saving

    def load(self, log: chatlog.ChatLog) -> None:
        self.timer.stop()
        self._writing = None
        self.log = log
        self.stick = True
        self._rebuild()

    def setHtml(self, saved: str) -> None:  # noqa: N802 (like Qt's text widgets)
        self.load(chatlog.loads(saved))

    def clear(self) -> None:
        self.load(chatlog.ChatLog())

    def toHtml(self) -> str:  # noqa: N802
        return self.log.dumps(self.theme)

    def toPlainText(self) -> str:  # noqa: N802
        return self.log.to_text()
