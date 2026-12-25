"""Line icons of the chat, drawn here from a few strokes each, in any colour and for any screen density."""

from __future__ import annotations

from typing import Any

from PySide import QtCore, QtGui

STROKES = {       # on a 24 x 24 grid
    "sidebar": '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9.5 4.5v15"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "more": '<g fill="{c}" stroke="none"><circle cx="5.5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/>'
            '<circle cx="18.5" cy="12" r="1.6"/></g>',
    "send": '<path d="M12 19V5.5M6 11.5l6-6 6 6"/>',
    "stop": '<rect x="7" y="7" width="10" height="10" rx="1.8" fill="{c}"/>',
    "right": '<path d="M9.5 6l6 6-6 6"/>',
    "down": '<path d="M6 9.5l6 6 6-6"/>',
    "open": '<path d="M8 16L17 7M9.5 7H17v7.5"/>',
    "camera": '<rect x="3.5" y="7.5" width="17" height="12" rx="2.5"/><circle cx="12" cy="13.5" r="3.2"/>'
              '<path d="M8.5 7.5l1.5-3h4l1.5 3"/>',
    "clip": '<path d="M19 11l-7.4 7.4a4.2 4.2 0 0 1-6-6L13.4 4.7a2.9 2.9 0 0 1 4.1 4.1l-7.6 7.6'
            'a1.5 1.5 0 0 1-2.1-2.1L14.5 7.6"/>',
    "folder": '<path d="M3.5 18V6.5a1.5 1.5 0 0 1 1.5-1.5h4l2 2.5h8a1.5 1.5 0 0 1 1.5 1.5v9'
              'a1.5 1.5 0 0 1-1.5 1.5h-14a1.5 1.5 0 0 1-1.5-1.5z"/>',
    "print": '<path d="M12 3.5l7.5 4.2v8.6L12 20.5l-7.5-4.2V7.7z"/><path d="M4.5 7.7L12 12l7.5-4.3M12 12v8.5"/>',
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
    else:
        button.setText(FALLBACK[name])
