"""The chat's title row and the box you type in: attachments, model, permissions and one send/stop button."""

from __future__ import annotations

import html
from typing import Any

from PySide import QtCore, QtGui, QtWidgets

from . import icons, look, skin, tips
from .common import MODE_LABELS, _params
from .stream import PERMISSION_MODES
from .widgets import _Input

PLACEHOLDER = "Ask Claude to build or change something"
INPUT_TIP = ("Enter sends, Shift+Enter starts a new line, / lists the commands. Files, pictures and objects from the "
             "model tree can be dropped here.")


def _hidden_box(parent: Any) -> QtWidgets.QComboBox:
    """Holds the choices of a menu (never shown itself)."""
    box = QtWidgets.QComboBox(parent)
    box.hide()
    return box


class _Title(QtWidgets.QLabel):
    """One line that ends in … when there is no room."""

    def __init__(self) -> None:
        super().__init__()
        self.whole = ""
        self.setTextFormat(QtCore.Qt.PlainText)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)

    def show_text(self, text: str) -> None:
        self.whole = " ".join(text.split())
        self.setToolTip(text)
        self._fit()

    def _fit(self) -> None:
        self.setText(self.fontMetrics().elidedText(self.whole, QtCore.Qt.ElideRight, max(20, self.width())))

    def resizeEvent(self, e: Any) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(e)
        self._fit()


class ComposerMixin:
    def _icon_button(self, name: str, tip: str, clicked: Any = None) -> QtWidgets.QToolButton:
        btn = QtWidgets.QToolButton()
        btn.setObjectName("icon")
        btn.setToolTip(tip)
        btn.setAccessibleName(tip.split(":")[0].split(";")[0])
        btn.setCursor(QtCore.Qt.PointingHandCursor)
        if clicked is not None:
            btn.clicked.connect(clicked)
        self.icon_buttons.append((btn, name))
        return btn

    def _build_header(self) -> Any:
        head = QtWidgets.QHBoxLayout()
        head.setContentsMargins(10, 8, 10, 6)
        head.setSpacing(4)
        self.side_btn = self._icon_button("sidebar", "Show or hide the conversation list")
        self.side_btn.setCheckable(True)
        self.side_btn.toggled.connect(self._toggle_sidebar)
        head.addWidget(self.side_btn)
        names = QtWidgets.QVBoxLayout()
        names.setContentsMargins(6, 0, 0, 0)
        names.setSpacing(1)
        self.title_label = _Title()
        font = self.title_label.font()
        font.setBold(True)
        self.title_label.setFont(font)
        self.mode_label = QtWidgets.QLabel()
        self.mode_label.setObjectName("muted")
        small = self.mode_label.font()
        small.setPointSizeF(max(8.0, small.pointSizeF() * 0.85))
        self.mode_label.setFont(small)
        for label in (self.title_label, self.mode_label):
            label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
            names.addWidget(label)
        head.addLayout(names, 1)
        self.version_label = QtWidgets.QLabel()                # the running version, or the update that waits
        self.version_label.setObjectName("muted")
        self.version_label.setFont(small)
        self.version_label.setContentsMargins(0, 0, 4, 0)
        self.version_label.linkActivated.connect(lambda _url: self.update_addon())
        self._show_version()
        head.addWidget(self.version_label)
        self.new_btn = self._icon_button("plus", "New conversation", lambda: self.new_conversation())
        head.addWidget(self.new_btn)
        self.print_btn = self._icon_button("print", "3D print: export the model for a 3D printer", self._print_export)
        head.addWidget(self.print_btn)
        self.files_btn = self._icon_button("folder", "Files of this model: exports, print files, pictures; newest "
                                                     "first", self.show_files)
        head.addWidget(self.files_btn)
        self.menu_btn = self._icon_button("more", "Menu: subscription or API key, conversations, settings, debug "
                                                  "report")
        self.menu_btn.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        self.menu_btn.setMenu(self._build_menu())
        head.addWidget(self.menu_btn)
        return head

    def _build_composer(self) -> QtWidgets.QWidget:
        box = QtWidgets.QFrame()
        box.setObjectName("composer")
        lay = QtWidgets.QVBoxLayout(box)
        lay.setContentsMargins(12, 10, 8, 8)
        lay.setSpacing(6)
        self.attach_row = QtWidgets.QWidget()
        self.attach_lay = QtWidgets.QHBoxLayout(self.attach_row)
        self.attach_lay.setContentsMargins(0, 0, 0, 0)
        self.attach_lay.addStretch(1)
        self.attach_row.setVisible(False)
        lay.addWidget(self.attach_row)
        self.input = _Input()
        self.input.setObjectName("chatInput")
        self.input.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.input.setPlaceholderText(PLACEHOLDER)
        self.input.setToolTip(INPUT_TIP)
        self.input.submitted.connect(self.send)
        self.input.dropped.connect(self.handle_drop)
        self.input.escaped.connect(self.skip_feedback)
        self.input.textChanged.connect(self._update_send)
        lay.addWidget(self.input)

        row = QtWidgets.QHBoxLayout()
        row.setSpacing(2)
        self.add_btn = self._icon_button("plus", "Add files or a picture of the 3D view")
        self.add_btn.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        add = QtWidgets.QMenu(self)
        add.setToolTipsVisible(True)
        self.add_actions = []
        for icon, label, tip, run in (
                ("clip", "Attach files…", "Pictures, PDFs and text files are sent with their content, CAD files can "
                                          "be imported. Dropping or pasting files works too.", self.attach_files),
                ("camera", "Picture of the 3D view", "Shows the current 3D view in the conversation",
                 self.insert_view_image)):
            act = add.addAction(label)
            act.setToolTip(tip)
            act.triggered.connect(lambda _=False, r=run: r())
            self.add_actions.append((act, icon))
        self.add_btn.setMenu(add)
        row.addWidget(self.add_btn)

        # the lists live in hidden boxes; the two chips show and change them
        self.model_box, self.effort_box, self.pmode_box = (_hidden_box(self) for _ in range(3))
        for m in PERMISSION_MODES:
            self.pmode_box.addItem(MODE_LABELS.get(m, m), m)
            self.pmode_box.setItemData(self.pmode_box.count() - 1, tips.MODE_TIPS.get(m, ""), QtCore.Qt.ToolTipRole)
        self.auto_btn = QtGui.QAction("Auto: allow everything without asking", self)
        self.auto_btn.setCheckable(True)
        self.auto_btn.setToolTip("Auto: allow every action Claude asks for, answer its questions with the "
                                 "recommended option and accept its plans, without asking you. Deny rules in your "
                                 "Claude Code settings still apply.")
        self.model_chip = self._chip("Model and effort (like /model and /effort)", self._fill_model_menu)
        self.mode_chip = self._chip("When Claude asks before acting", self._fill_mode_menu)
        row.addWidget(self.model_chip)
        row.addWidget(self.mode_chip)
        row.addStretch(1)
        self.send_btn = QtWidgets.QToolButton()
        self.send_btn.setObjectName("send")
        self.send_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.send_btn.clicked.connect(self._send_or_stop)
        row.addWidget(self.send_btn)
        lay.addLayout(row)
        return box

    # ----- the two chips

    def _chip(self, tip: str, fill: Any) -> QtWidgets.QToolButton:
        btn = QtWidgets.QToolButton()
        btn.setObjectName("chip")
        btn.setToolTip(tip)
        btn.setCursor(QtCore.Qt.PointingHandCursor)
        btn.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        menu = QtWidgets.QMenu(self)
        menu.setToolTipsVisible(True)
        menu.aboutToShow.connect(lambda: fill(menu))
        fill_first = QtGui.QAction("…", menu)                  # an empty menu would never be about to show
        menu.addAction(fill_first)
        btn.setMenu(menu)
        return btn

    def _choices(self, menu: Any, box: QtWidgets.QComboBox) -> None:
        for i in range(box.count()):
            act = menu.addAction(box.itemText(i).removeprefix("Effort: "))
            act.setCheckable(True)
            act.setChecked(i == box.currentIndex())
            act.setToolTip(str(box.itemData(i, QtCore.Qt.ToolTipRole) or ""))
            act.triggered.connect(lambda _=False, n=i: box.setCurrentIndex(n))

    def _fill_model_menu(self, menu: Any) -> None:
        menu.clear()
        menu.addAction("Model").setEnabled(False)
        self._choices(menu, self.model_box)
        menu.addSeparator()
        menu.addAction("Effort: how long Claude thinks").setEnabled(False)
        self._choices(menu, self.effort_box)

    def _fill_mode_menu(self, menu: Any) -> None:
        for act in menu.actions():
            menu.removeAction(act)                             # not clear(): the Auto entry is kept
        self._choices(menu, self.pmode_box)
        menu.addSeparator()
        menu.addAction(self.auto_btn)

    def _pop_menu(self, chip: QtWidgets.QToolButton) -> None:
        """Opens a chip's menu from the keyboard (/model without a name)."""
        chip.menu().popup(chip.mapToGlobal(QtCore.QPoint(0, 0)))

    def _update_chips(self, *_: Any) -> None:
        model = self.model_box.currentText().split(" · ")[-1]
        effort = self.effort_box.currentText().removeprefix("Effort: ").split("→")[-1].split("(")[0].strip()
        self.model_chip.setText(f"{model} · {effort}" if effort else model)
        auto = self.auto_btn.isChecked()
        self.mode_chip.setText("Allows everything" if auto else self.pmode_box.currentText())
        self.mode_chip.setToolTip(self.auto_btn.toolTip() if auto else
                                  tips.MODE_TIPS.get(self.pmode_box.currentData() or "", ""))
        loud = "true" if auto or self.pmode_box.currentData() == "bypassPermissions" else "false"
        if self.mode_chip.property("warn") != loud:
            self.mode_chip.setProperty("warn", loud)
            self._polish(self.mode_chip)

    @staticmethod
    def _polish(widget: Any) -> None:
        """Take over a style that depends on a property."""
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    # ----- send or stop

    def _stops(self) -> bool:
        return self.is_busy and not self.input.toPlainText().strip() and not self.attachments

    def _send_or_stop(self) -> None:
        if self._stops():
            self.stop()
        else:
            self.send()

    def _update_send(self) -> None:
        stops = self._stops()
        nothing = not stops and not self.input.toPlainText().strip() and not self.attachments
        icons.put(self.send_btn, "stop" if stops else "send",
                  self.colors["muted"] if nothing else "#1f1f1e", 18)
        name = "Stop" if stops else "Send"
        if self.send_btn.accessibleName() != name:
            self.send_btn.setAccessibleName(name)
            self.send_btn.setToolTip("Stop Claude now; a FreeCAD operation already running finishes on its own"
                                     if stops else "Send your message (Enter). While Claude works it is queued and "
                                                   "read after the current step.")
        idle = "true" if nothing else "false"
        if self.send_btn.property("idle") != idle:
            self.send_btn.setProperty("idle", idle)
            self._polish(self.send_btn)

    # ----- light and dark

    def _follow_theme(self) -> None:
        """FreeCAD's theme can change while the chat is open; the chat has its own colours for light and dark."""
        self.probe.ensurePolished()
        dark = self.probe.palette().base().color().lightness() < 128
        if dark == self.dark:
            return
        self.dark, self.colors = dark, look.theme(dark)
        self.body.setStyleSheet(skin.style_sheet(self.colors))
        for btn, name in self.icon_buttons:
            icons.put(btn, name, self.colors["muted"])
        if icons.available():
            for act, name in self.add_actions:
                act.setIcon(QtGui.QIcon(icons.pixmap(name, self.colors["muted"])))
        self.conv_list.itemDelegate().colors = self.colors
        self.view.set_theme(self.colors)
        self._update_send()
        self._update_mode_label()
        self.refresh_conversations()

    def _update_title(self) -> None:
        item = self.store.active(self.current_key)
        part = self._current_part()
        text = (item or {}).get("title") or (part or {}).get("label") or "New conversation"
        self.title_label.show_text(text)

    def _show_plan(self, text: str, limits: str, level: str) -> None:
        color = {"critical": self.colors["error"], "warn": self.colors["accent"]}.get(level, self.colors["muted"])
        label = html.escape(text)
        if limits:
            label += f" · <span style='color:{color}'>{html.escape(limits)}</span>"
        self.mode_label.setText(label)

    def _load_choices(self) -> None:
        self.auto_btn.setChecked(_params().GetBool("AutoApprove", False))
        self.auto_btn.toggled.connect(self._on_auto_toggled)
        self.auto_btn.toggled.connect(self._update_chips)
        for box, changed in ((self.model_box, self._on_model_changed), (self.effort_box, self._on_effort_changed),
                             (self.pmode_box, self._on_pmode_changed)):
            box.currentIndexChanged.connect(changed)
            box.currentIndexChanged.connect(self._update_chips)
        self._update_chips()
