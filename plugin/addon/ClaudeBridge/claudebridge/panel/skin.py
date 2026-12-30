"""The style sheets of the chat panel and of ClaudeBridge's windows, for the light and the dark theme."""

from __future__ import annotations


def style_sheet(t: dict[str, str]) -> str:
    """Every rule names its widget, so FreeCAD's own theme cannot shine through and nothing outside changes."""
    return f"""
QWidget#chatBody, QWidget#chatSide, QScrollArea#chatView, QWidget#chatContent, QWidget#chatColumn {{
    background: {t['page']}; border: none; }}
QWidget#chatSide {{ background: {t['card']}; }}
QSplitter#chatSplit::handle {{ background: {t['line']}; }}
QSplitter#chatSplit::handle:horizontal {{ width: 1px; }}
QWidget#chatBody QLabel {{ background: transparent; border: none; color: {t['text']}; padding: 0; }}
QWidget#chatBody QLabel#muted {{ color: {t['muted']}; }}
QTextBrowser#chatText {{ background: transparent; border: none; padding: 0; margin: 0; color: {t['text']};
    selection-background-color: {t['link']}; selection-color: {t['page']}; }}
QFrame#bubble {{ background: {t['bubble']}; border: none; border-radius: 14px; }}
QFrame#card {{ background: {t['card']}; border: 1px solid {t['line']}; border-radius: 12px; }}
QFrame#problem {{ background: {t['error_bg']}; border: none; border-radius: 10px; }}
QFrame#problem QTextBrowser#chatText {{ color: {t['error']}; }}
QFrame#composer {{ background: {t['card']}; border: 1px solid {t['line']}; border-radius: 14px; }}
QPlainTextEdit#chatInput {{ background: transparent; border: none; padding: 0; color: {t['text']};
    selection-background-color: {t['link']}; selection-color: {t['page']}; }}
QToolButton#icon, QToolButton#chip, QPushButton#fold {{ background: transparent; border: none; margin: 0;
    min-width: 0; min-height: 0; color: {t['muted']}; }}
QToolButton#icon {{ border-radius: 7px; padding: 5px; }}
QToolButton#icon:hover, QToolButton#icon:checked, QToolButton#chip:hover {{ background: {t['hover']}; }}
QToolButton#icon::menu-indicator, QToolButton#chip::menu-indicator {{ image: none; width: 0; }}
QToolButton#chip {{ border-radius: 11px; padding: 4px 9px; }}
QToolButton#chip[warn="true"] {{ background: {t['accent']}; color: #1f1f1e; }}
QPushButton#side {{ background: transparent; border: none; border-radius: 7px; margin: 0; min-width: 0;
    min-height: 0; padding: 6px 7px; text-align: left; font-weight: normal; color: {t['text']}; }}
QPushButton#side:hover {{ background: {t['hover']}; }}
QPushButton#fold {{ text-align: left; padding: 2px 0; }}
QPushButton#fold:hover {{ color: {t['text']}; }}
QWidget#filesStrip {{ background: transparent; border: none; border-top: 1px solid {t['line']};
    border-bottom: 1px solid {t['line']}; }}
QPushButton#fileLink {{ background: transparent; border: none; margin: 0; min-width: 0; min-height: 0;
    padding: 2px 0; text-align: left; font-weight: normal; color: {t['link']}; }}
QPushButton#fileLink:hover, QPushButton#fileLink:focus {{ text-decoration: underline; }}
QPushButton#fileLink:disabled {{ color: {t['muted']}; }}
QPushButton#pill, QPushButton#main {{ min-width: 0; min-height: 0; margin: 0; padding: 5px 12px;
    border-radius: 8px; font-weight: normal; }}
QPushButton#pill {{ background: transparent; border: 1px solid {t['line']}; color: {t['text']}; }}
QPushButton#pill:hover {{ background: {t['hover']}; }}
QProgressBar {{ background: {t['line']}; border: none; border-radius: 2px; min-height: 4px; max-height: 4px; }}
QProgressBar::chunk {{ background: {t['accent']}; border-radius: 2px; }}
QPushButton#main {{ background: {t['text']}; border: 1px solid {t['text']}; color: {t['page']}; }}
QPushButton#main:hover {{ background: {t['muted']}; border-color: {t['muted']}; }}
QToolButton#send {{ background: {t['accent']}; border: none; border-radius: 15px; margin: 0; padding: 0;
    min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px; }}
QToolButton#send[idle="true"] {{ background: {t['line']}; }}
QToolButton#latest {{ background: {t['card']}; border: 1px solid {t['line']}; border-radius: 15px; padding: 0; }}
QListWidget#chatList {{ background: transparent; border: none; color: {t['text']}; outline: none; }}
QPushButton:focus#pill, QPushButton:focus#main {{ border: 1px solid {t['link']}; }}
QListWidget#chatList QScrollBar:vertical {{ background: transparent; width: 9px; margin: 0; border: none; }}
QListWidget#chatList QScrollBar::handle:vertical {{ background: {t['line']}; border-radius: 4px; min-height: 30px;
    margin: 1px; border: none; }}
QListWidget#chatList QScrollBar::add-line:vertical, QListWidget#chatList QScrollBar::sub-line:vertical {{
    height: 0; border: none; background: none; }}
QListWidget#chatList QScrollBar::add-page:vertical, QListWidget#chatList QScrollBar::sub-page:vertical {{
    background: transparent; }}
QScrollArea#chatView QScrollBar:vertical {{ background: transparent; width: 9px; margin: 0; border: none; }}
QScrollArea#chatView QScrollBar::handle:vertical {{ background: {t['line']}; border-radius: 4px; min-height: 30px;
    margin: 1px; border: none; }}
QScrollArea#chatView QScrollBar::add-line:vertical, QScrollArea#chatView QScrollBar::sub-line:vertical {{
    height: 0; border: none; background: none; }}
QScrollArea#chatView QScrollBar::add-page:vertical, QScrollArea#chatView QScrollBar::sub-page:vertical {{
    background: transparent; }}
"""


def window_sheet(t: dict[str, str], images: str) -> str:
    """For a window named claudeWindow (window.py)."""
    pics = images.replace("\\", "/")
    w = "QWidget#claudeWindow"
    field = f"{w} QLineEdit, {w} QSpinBox, {w} QDoubleSpinBox, {w} QComboBox"
    return f"""
{w} {{ background: {t['page']}; color: {t['text']}; }}
{w} QScrollArea#page, {w} QWidget#pageContent, {w} QStackedWidget {{ background: {t['page']}; border: none; }}
{w} QLabel {{ background: transparent; border: none; color: {t['text']}; padding: 0; }}
{w} QLabel#muted {{ color: {t['muted']}; font-size: 12px; }}
{w} QLabel#title {{ font-size: 17px; font-weight: 600; }}
{w} QLabel#heading {{ color: {t['muted']}; font-size: 12px; font-weight: 600; padding: 8px 0 0 0; }}
{w} QLabel#error {{ color: {t['error']}; }}
{w} QFrame#card {{ background: {t['card']}; border: 1px solid {t['line']}; border-radius: 12px; }}
{w} QFrame#firstRow {{ background: transparent; border: none; }}
{w} QFrame#row {{ background: transparent; border: none; border-top: 1px solid {t['line']}; border-radius: 0; }}
{w} QFrame#footer {{ background: {t['page']}; border: none; border-top: 1px solid {t['line']}; border-radius: 0; }}
{field} {{ background: {t['page']}; color: {t['text']}; border: 1px solid {t['line']}; border-radius: 7px;
    padding: 4px 8px; min-height: 20px; margin: 0; selection-background-color: {t['link']};
    selection-color: {t['page']}; }}
{w} QLineEdit:focus, {w} QSpinBox:focus, {w} QDoubleSpinBox:focus, {w} QComboBox:focus {{
    border: 1px solid {t['link']}; }}
{w} QLineEdit:disabled, {w} QSpinBox:disabled, {w} QDoubleSpinBox:disabled, {w} QComboBox:disabled {{
    color: {t['muted']}; }}
{w} QComboBox::drop-down {{ border: none; background: transparent; width: 24px; }}
{w} QComboBox::down-arrow {{ image: url("{pics}/down.png"); width: 12px; height: 12px; }}
{w} QComboBox QAbstractItemView {{ background: {t['card']}; color: {t['text']}; border: 1px solid {t['line']};
    selection-background-color: {t['hover']}; selection-color: {t['text']}; outline: none; }}
{w} QAbstractSpinBox::up-button, {w} QAbstractSpinBox::down-button {{ subcontrol-origin: border; width: 20px;
    border: none; background: transparent; }}
{w} QAbstractSpinBox::up-button {{ subcontrol-position: top right; margin: 2px 2px 0 0; }}
{w} QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; margin: 0 2px 2px 0; }}
{w} QAbstractSpinBox::up-button:hover, {w} QAbstractSpinBox::down-button:hover {{ background: {t['hover']};
    border-radius: 4px; }}
{w} QAbstractSpinBox::up-arrow {{ image: url("{pics}/up.png"); width: 10px; height: 10px; }}
{w} QAbstractSpinBox::down-arrow {{ image: url("{pics}/down.png"); width: 10px; height: 10px; }}
{w} QPushButton#pill, {w} QPushButton#main, {w} QPushButton#danger {{ min-width: 0; min-height: 20px; margin: 0;
    padding: 5px 14px; border-radius: 8px; font-weight: normal; }}
{w} QPushButton#pill {{ background: transparent; border: 1px solid {t['line']}; color: {t['text']}; }}
{w} QPushButton#pill:hover {{ background: {t['hover']}; }}
{w} QPushButton#danger {{ background: transparent; border: 1px solid {t['error']}; color: {t['error']}; }}
{w} QPushButton#danger:hover {{ background: {t['error_bg']}; }}
{w} QPushButton#main {{ background: {t['text']}; border: 1px solid {t['text']}; color: {t['page']}; }}
{w} QPushButton#main:hover {{ background: {t['muted']}; border-color: {t['muted']}; }}
{w} QPushButton#main:disabled, {w} QPushButton#pill:disabled {{ background: transparent; color: {t['muted']};
    border: 1px solid {t['line']}; }}
{w} QPushButton:focus#pill, {w} QPushButton:focus#main, {w} QPushButton:focus#danger {{
    border: 1px solid {t['link']}; }}
{w} QPushButton#chip {{ background: transparent; border: 1px solid {t['line']}; border-radius: 11px; margin: 0;
    min-width: 0; min-height: 0; padding: 4px 10px; color: {t['muted']}; font-weight: normal; }}
{w} QPushButton#chip:checked {{ background: {t['bubble']}; color: {t['text']}; }}
{w} QPushButton#chip:hover, {w} QPushButton#chip:focus {{ border: 1px solid {t['link']}; }}
{w} QPushButton#fold {{ background: transparent; border: none; margin: 0; padding: 6px 2px; min-height: 0;
    text-align: left; color: {t['muted']}; font-weight: normal; }}
{w} QPushButton#fold:hover, {w} QPushButton#fold:focus {{ color: {t['text']}; }}
{w} QListWidget#nav {{ background: {t['card']}; border: none; border-right: 1px solid {t['line']}; outline: none;
    padding: 12px 8px; border-radius: 0; }}
{w} QListWidget#nav::item {{ color: {t['text']}; border-radius: 7px; padding: 7px 8px; margin: 1px 0; border: none;
    background: transparent; }}
{w} QListWidget#nav::item:hover {{ background: {t['hover']}; }}
{w} QListWidget#nav::item:selected {{ background: {t['bubble']}; color: {t['text']}; }}
{w} QListWidget#files {{ background: {t['card']}; border: 1px solid {t['line']}; border-radius: 12px; outline: none;
    padding: 6px; color: {t['text']}; }}
{w} QListWidget#files::item {{ border-radius: 7px; padding: 6px 8px; border: none; background: transparent;
    color: {t['text']}; }}
{w} QListWidget#files::item:hover {{ background: {t['hover']}; }}
{w} QListWidget#files::item:selected {{ background: {t['bubble']}; color: {t['text']}; }}
{w} QTextBrowser {{ background: {t['card']}; color: {t['text']}; border: 1px solid {t['line']}; border-radius: 12px;
    padding: 8px; }}
{w} QProgressBar {{ background: {t['line']}; border: none; border-radius: 2px; min-height: 4px; max-height: 4px; }}
{w} QProgressBar::chunk {{ background: {t['accent']}; border-radius: 2px; }}
{w} QScrollBar:vertical {{ background: transparent; width: 9px; margin: 0; border: none; }}
{w} QScrollBar::handle:vertical {{ background: {t['line']}; border-radius: 4px; min-height: 30px; margin: 1px;
    border: none; }}
{w} QScrollBar::add-line:vertical, {w} QScrollBar::sub-line:vertical {{ height: 0; border: none;
    background: none; }}
{w} QScrollBar::add-page:vertical, {w} QScrollBar::sub-page:vertical {{ background: transparent; }}
"""


def menu_sheet(t: dict[str, str], images: str) -> str:
    """For the chat's menus (menus.py)."""
    pics = images.replace("\\", "/")
    return f"""
QMenu {{ background: {t['card']}; color: {t['text']}; border: 1px solid {t['line']}; border-radius: 10px;
    padding: 6px; margin: 0; }}
QMenu::item {{ background: transparent; color: {t['text']}; border: none; border-radius: 6px;
    padding: 6px 26px 6px 10px; margin: 0; min-width: 150px; }}
QMenu::item:selected {{ background: {t['hover']}; color: {t['text']}; }}
QMenu::item:disabled {{ background: transparent; color: {t['muted']}; }}
QMenu::icon {{ padding-left: 8px; }}
QMenu::separator {{ height: 1px; background: {t['line']}; margin: 6px 8px; }}
QMenu::right-arrow {{ image: url("{pics}/right.png"); width: 12px; height: 12px; margin-right: 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; margin-left: 8px; }}
QMenu::indicator:checked {{ image: url("{pics}/tick.png"); }}
QMenu::indicator:unchecked {{ image: none; }}
"""
