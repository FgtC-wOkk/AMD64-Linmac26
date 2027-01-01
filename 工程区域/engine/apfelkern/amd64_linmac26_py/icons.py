# SPDX-License-Identifier: GPL-3.0-or-later
"""Icons from the compiled Qt resource (resources.qrc -> resources.rcc).

SVG files live in assets/icons; resources.rcc is built from resources.qrc with Qt's
rcc tool and registered once at startup.  Line icons are drawn white in the
resource and tinted to the current theme colour here, so one icon set serves both
the dark and light palettes.
"""

from __future__ import annotations

import os

from PySide6 import QtCore, QtGui

from . import edition, theme

_loaded = False
_icon_cache: dict[tuple[str, str], QtGui.QIcon] = {}


def load_resources() -> bool:
    global _loaded
    if _loaded:
        return True
    _loaded = True
    rcc = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources.rcc")
    if os.path.isfile(rcc):
        return bool(QtCore.QResource.registerResource(rcc))
    return False


def raw_pixmap(name: str, size: int) -> QtGui.QPixmap:
    load_resources()
    pm = QtGui.QPixmap(f":/assets/icons/{name}.svg")
    if pm.isNull():
        return pm
    return pm.scaled(size, size, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                     QtCore.Qt.TransformationMode.SmoothTransformation)


def icon(name: str, color: str | None = None, size: int = 64) -> QtGui.QIcon:
    """A line icon tinted to `color` (defaults to the current theme's text colour)."""
    load_resources()
    col = color or theme.tokens()["text"]
    key = (name, col)
    if key in _icon_cache:
        return _icon_cache[key]
    src = QtGui.QIcon(f":/assets/icons/{name}.svg")
    pm = src.pixmap(size, size)
    if pm.isNull():
        _icon_cache[key] = src
        return src
    tinted = QtGui.QPixmap(pm.size())
    tinted.fill(QtCore.Qt.GlobalColor.transparent)
    p = QtGui.QPainter(tinted)
    p.drawPixmap(0, 0, pm)
    p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(tinted.rect(), QtGui.QColor(col))
    p.end()
    out = QtGui.QIcon(tinted)
    _icon_cache[key] = out
    return out


def app_icon() -> QtGui.QIcon:
    load_resources()
    return QtGui.QIcon(":/assets/icons/logo.svg")
