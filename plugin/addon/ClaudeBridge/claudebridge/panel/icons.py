# ruff: noqa: E501 (one stroke path per line reads better)
"""Line icons of the chat, drawn here from a few strokes each, in any colour and for any screen density."""

from __future__ import annotations

from typing import Any

from PySide import QtCore, QtGui

STROKES = {       # on a 24 x 24 grid
    "sidebar": '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9.5 4.5v15"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "more": '<g fill="{c}" stroke="none"><circle cx="5.5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="18.5" cy="12" r="1.6"/></g>',
    "send": '<path d="M12 19V5.5M6 11.5l6-6 6 6"/>',
    "stop": '<rect x="7" y="7" width="10" height="10" rx="1.8" fill="{c}"/>',
    "right": '<path d="M9.5 6l6 6-6 6"/>',
    "down": '<path d="M6 9.5l6 6 6-6"/>',
    "open": '<path d="M8 16L17 7M9.5 7H17v7.5"/>',
    "camera": '<rect x="3.5" y="7.5" width="17" height="12" rx="2.5"/><circle cx="12" cy="13.5" r="3.2"/>'
              '<path d="M8.5 7.5l1.5-3h4l1.5 3"/>',
    "clip": '<path d="M19 11l-7.4 7.4a4.2 4.2 0 0 1-6-6L13.4 4.7a2.9 2.9 0 0 1 4.1 4.1l-7.6 7.6a1.5 1.5 0 0 1-2.1-2.1L14.5 7.6"/>',
    "folder": '<path d="M3.5 18V6.5a1.5 1.5 0 0 1 1.5-1.5h4l2 2.5h8a1.5 1.5 0 0 1 1.5 1.5v9'
              'a1.5 1.5 0 0 1-1.5 1.5h-14a1.5 1.5 0 0 1-1.5-1.5z"/>',
    "print": '<path d="M12 3.5l7.5 4.2v8.6L12 20.5l-7.5-4.2V7.7z"/><path d="M4.5 7.7L12 12l7.5-4.3M12 12v8.5"/>',
    "code": '<path d="M8.5 7.5L4 12l4.5 4.5M15.5 7.5L20 12l-4.5 4.5"/>',
    "measure": '<rect x="3" y="8.5" width="18" height="7" rx="1.5"/><path d="M7 8.5v3M11 8.5v3M15 8.5v3"/>',
    "eye": '<path d="M2.8 12s3.4-6 9.2-6 9.2 6 9.2 6-3.4 6-9.2 6-9.2-6-9.2-6z"/><circle cx="12" cy="12" r="2.6"/>',
    "check": '<circle cx="12" cy="12" r="8.5"/><path d="M8.3 12.3l2.6 2.6 4.9-5.3"/>',
    "globe": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c5 5 5 12 0 17M12 3.5c-5 5-5 12 0 17"/>',
    "terminal": '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><path d="M7.5 10l2.5 2.2-2.5 2.2M12.5 15h4"/>',
    "file": '<path d="M6.5 3.5h7l4 4v13h-11z"/><path d="M13.5 3.5v4h4"/>',
    "edit": '<path d="M4.5 19.5l1-4.2L16.3 4.5l3.2 3.2L8.7 18.5z"/><path d="M14 6.8l3.2 3.2"/>',
    "compare": '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><path d="M12 5v14"/>',
    "book": '<path d="M12 6.5c-2-1.5-4.5-2-8-2v13.5c3.5 0 6 .5 8 2 2-1.5 4.5-2 8-2V4.5c-3.5 0-6 .5-8 2zM12 6.5V20"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11.3v4.7M12 8v.1"/>',
    "warn": '<path d="M12 4l9 15.5H3z"/><path d="M12 10v4.5M12 17v.1"/>',
    "thought": '<path d="M9 18.5h6M10 21h4"/><path d="M8.8 15.5c-1.8-1.3-2.8-3-2.8-5a6 6 0 0 1 12 0c0 2-1 3.7-2.8 5z"/>',
    "tool": '<path d="M19.5 7.5a4.8 4.8 0 0 1-6.4 5.7l-5.8 5.8a1.9 1.9 0 0 1-2.7-2.7l5.8-5.8A4.8 4.8 0 0 1 16.1 4.1l-2.6 2.7 3 3z"/>',
    "chat": '<path d="M5.5 5h13A1.5 1.5 0 0 1 20 6.5v9a1.5 1.5 0 0 1-1.5 1.5H11l-4.5 3.5V17h-1A1.5 1.5 0 0 1 4 15.5v-9'
            'A1.5 1.5 0 0 1 5.5 5z"/>',
    "pin": '<path d="M9 3.8h6M10 3.8v6l-3 3.7h10l-3-3.7v-6M12 13.5v6.7"/>',
    "trash": '<path d="M5 7h14M9.5 7V4.5h5V7M6.8 7l.9 12.5h8.6L17.2 7M10.3 10.5v5.5M13.7 10.5v5.5"/>',
    "settings": '<path d="M4 7.5h9M17.5 7.5H20M4 16.5h2.5M11 16.5h9"/><circle cx="15.2" cy="7.5" r="2.3"/><circle cx="8.8" cy="16.5" r="2.3"/>',
    "refresh": '<path d="M19 12a7 7 0 1 1-2.2-5.1"/><path d="M19.3 3.8v4h-4"/>',
    "user": '<circle cx="12" cy="8.3" r="3.8"/><path d="M4.8 19.8c.8-3.7 3.6-5.6 7.2-5.6s6.4 1.9 7.2 5.6"/>',
    "key": '<circle cx="8" cy="15.5" r="4"/><path d="M11 12.6l8-8M15.5 8.1l2.8 2.8"/>',
    "close": '<path d="M7 7l10 10M17 7L7 17"/>',
}


def available() -> bool:
    try:
        from PySide import QtSvg  # noqa: F401
    except ImportError:
        return False
    return True


def pixmap(name: str, color: str, size: int = 18, ratio: float = 2.0) -> Any:
    from PySide import QtSvg

    body = STROKES[name].replace("{c}", color)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    pix = QtGui.QPixmap(int(size * ratio), int(size * ratio))
    pix.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(pix)
    QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode())).render(painter)
    painter.end()
    pix.setDevicePixelRatio(ratio)
    return pix


FALLBACK = {"sidebar": "|", "plus": "+", "more": "...", "send": "↑", "stop": "■", "right": "›", "down": "⌄",
            "open": "↗", "camera": "View", "clip": "File", "folder": "Files", "print": "3D", "close": "×"}


def put(button: Any, name: str, color: str, size: int = 18) -> None:
    """Give a button its icon; without Qt's SVG module (some Linux packages leave it out) a short text."""
    if button.property("icon_shown") == f"{name}{color}{size}":
        return
    button.setProperty("icon_shown", f"{name}{color}{size}")
    if available():
        button.setIcon(QtGui.QIcon(pixmap(name, color, size, max(2.0, button.devicePixelRatioF()))))
        button.setIconSize(QtCore.QSize(size, size))
    elif not button.property("labelled"):
        button.setText(FALLBACK[name])
