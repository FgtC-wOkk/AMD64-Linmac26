# SPDX-License-Identifier: GPL-3.0-or-later
"""Small shared widgets built with layout managers and themed via objectName/QSS."""

from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from . import icons


def button(text: str, variant: str | None = None, icon_name: str | None = None,
           handler=None, tooltip: str | None = None, parent: QtWidgets.QWidget | None = None) -> QtWidgets.QPushButton:
    b = QtWidgets.QPushButton(text, parent)
    if variant:
        b.setProperty("variant", variant)
    if icon_name:
        b.setIcon(icons.icon(icon_name))
        b.setIconSize(QtCore.QSize(16, 16))
        b.setProperty("iconName", icon_name)
    if tooltip:
        b.setToolTip(tooltip)
    if handler is not None:
        b.clicked.connect(handler)
    b.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    return b


def label(text: str, name: str | None = None, wrap: bool = False) -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(text)
    if name:
        lab.setObjectName(name)
    if wrap:
        lab.setWordWrap(True)
    return lab


def separator() -> QtWidgets.QFrame:
    line = QtWidgets.QFrame()
    line.setObjectName("separator")
    line.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
    return line


def badge(text: str, tone: str = "muted") -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(text)
    lab.setObjectName("badge")
    lab.setProperty("tone", tone)
    return lab


def set_badge(lab: QtWidgets.QLabel, text: str, tone: str) -> None:
    lab.setText(text)
    lab.setProperty("tone", tone)
    lab.style().unpolish(lab)
    lab.style().polish(lab)


class Card(QtWidgets.QFrame):
    """A rounded surface card; put rows into `card.body` (QVBoxLayout)."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.body = QtWidgets.QVBoxLayout(self)
        self.body.setContentsMargins(18, 16, 18, 16)
        self.body.setSpacing(10)


class Row(QtWidgets.QFrame):
    """A settings row: title + optional hint on the left, control on the right."""

    def __init__(self, title: str, control, hint: str | None = None,
                 parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("row")
        if isinstance(control, QtCore.QObject) and not isinstance(control, QtWidgets.QWidget) \
                and isinstance(control, QtWidgets.QLayout):
            holder = QtWidgets.QWidget()
            holder.setLayout(control)
            control = holder
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(16)
        text = QtWidgets.QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label(title, "rowLabel", wrap=True))
        if hint:
            text.addWidget(label(hint, "rowHint", wrap=True))
        lay.addLayout(text, 1)
        lay.addWidget(control, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.control = control


class ScrollPage(QtWidgets.QScrollArea):
    """A vertical scrolling page whose content layout is `page.body`."""

    def __init__(self, margins: tuple[int, int, int, int] = (26, 22, 26, 22),
                 spacing: int = 14, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inner = QtWidgets.QWidget()
        self.inner.setObjectName("scrollInner")
        self.body = QtWidgets.QVBoxLayout(self.inner)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(spacing)
        self.setWidget(self.inner)


def page_header(title: str, subtitle: str | None = None) -> QtWidgets.QWidget:
    w = QtWidgets.QWidget()
    w.setObjectName("pageBody")
    lay = QtWidgets.QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 4)
    lay.setSpacing(4)
    lay.addWidget(label(title, "pageTitle", wrap=True))
    if subtitle:
        lay.addWidget(label(subtitle, "heroSub", wrap=True))
    return w


def vbox(widget: QtWidgets.QWidget, margins: tuple[int, int, int, int] = (0, 0, 0, 0),
         spacing: int = 10) -> QtWidgets.QVBoxLayout:
    lay = QtWidgets.QVBoxLayout(widget)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return lay


def hbox(margins: tuple[int, int, int, int] = (0, 0, 0, 0), spacing: int = 10) -> QtWidgets.QHBoxLayout:
    lay = QtWidgets.QHBoxLayout()
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return lay
