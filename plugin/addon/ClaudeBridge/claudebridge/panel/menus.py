"""The chat's menus: rounded cards in the chat's colours, with icons and small headings instead of the system's look."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide import QtCore, QtGui, QtWidgets

from . import icons, skin, window


def dress(menu: Any, colors: dict[str, str], ratio: float = 2.0) -> None:
    """The chat's colours for a menu and the icons in it."""
    menu.setStyleSheet(skin.menu_sheet(colors, window.IMAGES))
    if not icons.available():
        return
    for act in menu.actions():
        name = act.property("line_icon")
        if name:
            act.setIcon(QtGui.QIcon(icons.pixmap(name, colors["muted"], 16, max(2.0, ratio))))
            act.setIconVisibleInMenu(True)          # a Mac leaves icons in menus out by itself


def round_off(menu: Any) -> Any:
    """Without the system's square frame, so that the corners can be round."""
    menu.setWindowFlags(menu.windowFlags() | QtCore.Qt.FramelessWindowHint | QtCore.Qt.NoDropShadowWindowHint)
    menu.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
    menu.setToolTipsVisible(True)
    return menu


def new(panel: Any, title: str = "") -> Any:
    """An empty menu of the chat panel; it takes the panel's colours each time it opens (they follow FreeCAD's)."""
    menu = round_off(QtWidgets.QMenu(title, panel))
    menu.aboutToShow.connect(lambda: dress(menu, panel.colors, panel.devicePixelRatioF()))
    return menu


def add(menu: Any, text: str, run: Callable[[], Any], icon: str = "", tip: str = "") -> Any:
    act = menu.addAction(text)
    if icon:
        act.setProperty("line_icon", icon)
    if tip:
        act.setToolTip(tip)
    act.triggered.connect(lambda *_: run())
    return act


def heading(menu: Any, text: str) -> Any:
    act = menu.addAction(text)
    act.setEnabled(False)
    font = QtGui.QFont(menu.font())
    font.setPointSizeF(max(8.0, font.pointSizeF() * 0.85))
    font.setBold(True)
    act.setFont(font)
    return act
