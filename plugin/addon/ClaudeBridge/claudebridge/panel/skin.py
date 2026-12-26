"""The style sheet of the chat panel, for the light and the dark theme."""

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
QPushButton#pill, QPushButton#main {{ min-width: 0; min-height: 0; margin: 0; padding: 5px 12px;
    border-radius: 8px; font-weight: normal; }}
QPushButton#pill {{ background: transparent; border: 1px solid {t['line']}; color: {t['text']}; }}
QPushButton#pill:hover {{ background: {t['hover']}; }}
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
