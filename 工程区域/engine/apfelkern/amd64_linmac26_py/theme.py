# SPDX-License-Identifier: GPL-3.0-or-later
"""One place for the application's whole look.

Fusion (Qt's built-in, platform-independent style) draws every control; a fixed
QPalette supplies the base colours, and a single global QSS (generated from the
token table below) styles spacing, radii, borders and states.  Both themes are
complete dictionaries, so the result does not depend on the desktop environment.
"""

from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

DARK = {
    "name": "dark",
    "bg": "#13161b",
    "surface": "#1a1f26",
    "surface_alt": "#222833",
    "surface_hover": "#2a3240",
    "border": "#2c3441",
    "border_strong": "#3c4658",
    "text": "#e7eaf0",
    "text_muted": "#98a2b3",
    "accent": "#7aa2f7",
    "accent_hover": "#93b4fb",
    "accent_text": "#0e141f",
    "danger": "#f7768e",
    "danger_border": "#5a3740",
    "success": "#6fd3b4",
    "warn": "#e0af68",
    "selection": "#33415e",
}

LIGHT = {
    "name": "light",
    "bg": "#f3f5f8",
    "surface": "#ffffff",
    "surface_alt": "#edf1f6",
    "surface_hover": "#e2e8f1",
    "border": "#d8dfe9",
    "border_strong": "#c2ccda",
    "text": "#1b2230",
    "text_muted": "#5c6879",
    "accent": "#3b6fd8",
    "accent_hover": "#2f5fc4",
    "accent_text": "#ffffff",
    "danger": "#c53a52",
    "danger_border": "#e3b8c0",
    "success": "#17896f",
    "warn": "#a3670b",
    "selection": "#cfe0fb",
}

_current: dict[str, str] = dict(DARK)

_QSS = """
QMainWindow, QDialog {{ background: {bg}; }}
QWidget {{ color: {text}; font-size: 13px; }}
QWidget#homePage, QWidget#pageBody {{ background: transparent; }}
QLabel {{ background: transparent; }}
QLabel#heroTitle {{ font-size: 32px; font-weight: 700; color: {text}; }}
QLabel#heroSub {{ font-size: 14px; color: {text_muted}; }}
QLabel#pageTitle {{ font-size: 21px; font-weight: 700; color: {text}; }}
QLabel#sectionTitle {{ font-size: 14px; font-weight: 600; color: {text}; }}
QLabel#muted, QLabel#caption {{ color: {text_muted}; font-size: 12px; }}
QLabel#rowLabel {{ font-size: 13px; font-weight: 500; }}
QLabel#rowHint {{ color: {text_muted}; font-size: 12px; }}
QLabel#statusText {{ font-size: 13px; }}
QLabel#stepLabel {{ color: {text_muted}; font-size: 12px; }}
QLabel#toast {{ background: {surface_alt}; border: 1px solid {border_strong}; border-radius: 10px; padding: 8px 14px; color: {text}; }}
QLabel#badge {{ border-radius: 10px; padding: 3px 10px; font-size: 12px; font-weight: 600; }}
QLabel#badge[tone="ok"] {{ background: rgba(111, 211, 180, 0.14); color: {success}; }}
QLabel#badge[tone="muted"] {{ background: {surface_alt}; color: {text_muted}; }}
QLabel#badge[tone="warn"] {{ background: rgba(224, 175, 104, 0.14); color: {warn}; }}
QLabel#badge[tone="bad"] {{ background: rgba(247, 118, 142, 0.14); color: {danger}; }}
QFrame#card {{ background: {surface}; border: 1px solid {border}; border-radius: 14px; }}
QFrame#row {{ background: transparent; border: none; }}
QFrame#separator {{ background: {border}; max-height: 1px; min-height: 1px; border: none; }}
QFrame#sidebar {{ background: {surface}; border-right: 1px solid {border}; }}
QFrame#topBar {{ background: {bg}; border-bottom: 1px solid {border}; }}
QPushButton {{
  background: {surface_alt}; color: {text}; border: 1px solid {border_strong};
  border-radius: 10px; padding: 7px 16px; min-height: 20px;
}}
QPushButton:hover {{ background: {surface_hover}; }}
QPushButton:pressed {{ background: {surface}; }}
QPushButton:disabled {{ color: {text_muted}; border-color: {border}; background: {surface}; }}
QPushButton:focus {{ border-color: {accent}; }}
QPushButton[variant="primary"] {{ background: {accent}; color: {accent_text}; border-color: {accent}; font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ background: {accent_hover}; border-color: {accent_hover}; }}
QPushButton[variant="primary"]:disabled {{ background: {surface_alt}; color: {text_muted}; border-color: {border}; }}
QPushButton[variant="danger"] {{ color: {danger}; border-color: {danger_border}; background: {surface}; }}
QPushButton[variant="danger"]:hover {{ background: rgba(247, 118, 142, 0.12); }}
QPushButton[variant="ghost"] {{ background: transparent; border-color: transparent; color: {text_muted}; }}
QPushButton[variant="ghost"]:hover {{ background: {surface_alt}; color: {text}; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 9px; padding: 5px; }}
QToolButton:hover {{ background: {surface_alt}; }}
QToolButton::menu-indicator {{ image: none; }}
QLineEdit, QComboBox, QSpinBox {{
  background: {surface_alt}; color: {text}; border: 1px solid {border_strong};
  border-radius: 8px; padding: 6px 10px; min-height: 20px;
  selection-background-color: {accent}; selection-color: {accent_text};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {accent}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: {text_muted}; }}
QComboBox {{ padding-right: 28px; }}
QComboBox::drop-down {{ border: none; width: 26px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url(:/assets/icons/chevron-down.svg); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
  background: {surface}; color: {text}; border: 1px solid {border_strong};
  selection-background-color: {selection}; selection-color: {text}; outline: 0;
}}
QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{
  width: 18px; height: 18px; border-radius: 5px;
  border: 1px solid {border_strong}; background: {surface_alt};
}}
QCheckBox::indicator:hover {{ border-color: {accent}; }}
QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent}; image: url(:/assets/icons/check.svg); }}
QListWidget {{ background: transparent; border: none; outline: 0; }}
QListWidget::item {{ padding: 8px 10px; border-radius: 9px; color: {text}; }}
QListWidget::item:hover {{ background: {surface_alt}; }}
QListWidget::item:selected {{ background: {selection}; color: {text}; }}
QListWidget::item:selected:active {{ background: {selection}; color: {text}; }}
QScrollArea {{ background: transparent; border: none; }}
QWidget#scrollInner {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {border_strong}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {border_strong}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QProgressBar {{ border: 1px solid {border}; border-radius: 7px; background: {surface_alt}; text-align: center; color: {text}; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 6px; }}
QPlainTextEdit {{ background: {surface_alt}; color: {text}; border: 1px solid {border}; border-radius: 10px; padding: 8px; selection-background-color: {accent}; selection-color: {accent_text}; }}
QStatusBar {{ background: {surface}; color: {text_muted}; border-top: 1px solid {border}; }}
QStatusBar::item {{ border: none; }}
QToolTip {{ background: {surface_alt}; color: {text}; border: 1px solid {border_strong}; padding: 4px 6px; }}
QMessageBox {{ background: {surface}; }}
QMenu {{ background: {surface}; color: {text}; border: 1px solid {border_strong}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 24px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {surface_hover}; }}
QFrame#screenPage {{ background: #000000; border: none; }}
QToolButton#screenHandle {{
  background: rgba(26, 31, 38, 0.72); border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 12px; padding: 3px 10px;
}}
QToolButton#screenHandle:hover {{ background: rgba(42, 50, 64, 0.88); }}
"""


def tokens() -> dict[str, str]:
    return _current


def _effective_mode(mode: str) -> str:
    if mode == "system":
        try:
            hints = QtWidgets.QApplication.styleHints()
            scheme = hints.colorScheme()
            if scheme == QtCore.Qt.ColorScheme.Light:
                return "light"
            if scheme == QtCore.Qt.ColorScheme.Dark:
                return "dark"
        except Exception:
            pass
        return "dark"
    return "light" if mode == "light" else "dark"


def make_palette(t: dict[str, str]) -> QtGui.QPalette:
    p = QtGui.QPalette()
    roles = {
        QtGui.QPalette.ColorRole.Window: t["bg"],
        QtGui.QPalette.ColorRole.WindowText: t["text"],
        QtGui.QPalette.ColorRole.Base: t["surface_alt"],
        QtGui.QPalette.ColorRole.AlternateBase: t["surface"],
        QtGui.QPalette.ColorRole.ToolTipBase: t["surface_alt"],
        QtGui.QPalette.ColorRole.ToolTipText: t["text"],
        QtGui.QPalette.ColorRole.Text: t["text"],
        QtGui.QPalette.ColorRole.Button: t["surface_alt"],
        QtGui.QPalette.ColorRole.ButtonText: t["text"],
        QtGui.QPalette.ColorRole.BrightText: "#ffffff",
        QtGui.QPalette.ColorRole.Highlight: t["accent"],
        QtGui.QPalette.ColorRole.HighlightedText: t["accent_text"],
        QtGui.QPalette.ColorRole.Link: t["accent"],
        QtGui.QPalette.ColorRole.PlaceholderText: t["text_muted"],
        QtGui.QPalette.ColorRole.Mid: t["border"],
        QtGui.QPalette.ColorRole.Dark: t["border_strong"],
        QtGui.QPalette.ColorRole.Light: t["surface_hover"],
        QtGui.QPalette.ColorRole.Midlight: t["border"],
    }
    for role, value in roles.items():
        p.setColor(role, QtGui.QColor(value))
    for role in (QtGui.QPalette.ColorRole.WindowText, QtGui.QPalette.ColorRole.Text,
                 QtGui.QPalette.ColorRole.ButtonText):
        p.setColor(QtGui.QPalette.ColorGroup.Disabled, role, QtGui.QColor(t["text_muted"]))
    return p


def apply_theme(app: QtWidgets.QApplication, mode: str = "dark") -> dict[str, str]:
    """Apply Fusion style, fixed palette and global QSS. Returns the active tokens."""
    global _current
    _current = dict(LIGHT if _effective_mode(mode) == "light" else DARK)
    style = QtWidgets.QStyleFactory.create("Fusion")
    if style is not None:
        app.setStyle(style)
    app.setPalette(make_palette(_current))
    app.setStyleSheet(_QSS.format(**_current))
    return _current


def color(role: str) -> QtGui.QColor:
    return QtGui.QColor(_current.get(role, _current["text"]))
