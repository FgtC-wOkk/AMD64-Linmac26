# SPDX-License-Identifier: GPL-3.0-or-later
"""PySide6 host UI for AMD64 Linmac26.

Qt Widgets + Fusion style, one global QSS and fixed QPalette (theme.py), layout
managers everywhere, SVG icons compiled into a Qt resource (assets/icons -> resources.qrc).
"""
from .edition import VERSION

__all__ = ["VERSION"]
