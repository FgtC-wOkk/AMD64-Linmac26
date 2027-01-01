# SPDX-License-Identifier: GPL-3.0-or-later
"""Panel link (IDFB/IDPW protocol) and the guest screen widget.

The link uses a plain Python socket watched by QtCore.QSocketNotifier, so the
PySide6 host needs only QtCore/QtGui/QtWidgets (no QtNetwork module).
"""

from __future__ import annotations

import errno
import socket
import struct

from PySide6 import QtCore, QtGui, QtWidgets

K_PANEL_FRAME = 0x42464449      # 'IDFB'
K_PANEL_POWER = 0x57504449      # 'IDPW'
K_PANEL_SENSOR = 0x52534449     # 'IDSR'
K_PANEL_TOUCH = 0x43544449      # 'IDTC'
K_PANEL_KEY = 0x594B4449        # 'IDKY'
K_PANEL_WHEEL = 0x52434449      # 'IDCR'
K_PANEL_POINTER = 0x52504449    # 'IDPR'
POINTER_LEFT, POINTER_RIGHT, POINTER_MIDDLE = 1, 2, 4


class PanelLink(QtCore.QObject):
    frameReady = QtCore.Signal(QtGui.QImage, int)
    powerChanged = QtCore.Signal(bool, int)  # on, refresh rate
    connectedChanged = QtCore.Signal(bool)

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.sock: socket.socket | None = None
        self.notifier: QtCore.QSocketNotifier | None = None
        self.buf = bytearray()
        self.port = 0
        self.wanted = False
        self.retry = QtCore.QTimer(self)
        self.retry.setInterval(250)
        self.retry.timeout.connect(self._try_connect)

    # --- connection ---------------------------------------------------------
    def start(self, port: int) -> None:
        self.port = port
        self.wanted = True
        self.retry.start()
        self._try_connect()

    def stop(self) -> None:
        self.wanted = False
        self.retry.stop()
        self._drop()

    def connected(self) -> bool:
        return self.sock is not None

    def _try_connect(self) -> None:
        if not self.wanted or self.sock is not None or self.port <= 0:
            return
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.settimeout(0.5)
            s.connect(("127.0.0.1", self.port))
        except OSError:
            s.close()
            return
        s.setblocking(False)
        self.sock = s
        self.buf.clear()
        self.notifier = QtCore.QSocketNotifier(s.fileno(), QtCore.QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self._on_readable)
        self.connectedChanged.emit(True)

    def _drop(self) -> None:
        was = self.sock is not None
        if self.notifier is not None:
            self.notifier.setEnabled(False)
            self.notifier.deleteLater()
            self.notifier = None
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        self.buf.clear()
        if was:
            self.connectedChanged.emit(False)

    def _on_readable(self, *_args) -> None:
        if self.sock is None:
            return
        got = False
        while True:
            try:
                data = self.sock.recv(1 << 20)
            except BlockingIOError:
                break
            except OSError:
                self._drop()
                return
            if not data:
                self._drop()
                return
            self.buf.extend(data)
            got = True
            if len(data) < (1 << 20):
                break
        if got:
            self._parse()

    def _parse(self) -> None:
        size = len(self.buf)
        pos = 0
        frame_at = -1
        frame_w = frame_h = frame_seq = 0
        while size - pos >= 16:
            magic, a, b, c = struct.unpack_from("<IIII", self.buf, pos)
            body = 0
            if magic == K_PANEL_FRAME:
                w, h, seq = a, b, c
                if w == 0 or h == 0 or w > 16384 or h > 16384:
                    self._drop()
                    return
                body = w * h * 4
            if size - pos < 16 + body:
                break
            if magic == K_PANEL_FRAME:
                frame_at = pos + 16
                frame_w, frame_h, frame_seq = w, h, seq
            elif magic == K_PANEL_POWER:
                self.powerChanged.emit(a != 0, b)
            # other header-only messages (sensor rates) carry nothing to show here
            pos += 16 + body
        image = QtGui.QImage()
        if frame_at >= 0:
            raw = bytes(self.buf[frame_at:frame_at + frame_w * frame_h * 4])
            image = QtGui.QImage(raw, frame_w, frame_h, frame_w * 4,
                                 QtGui.QImage.Format.Format_RGBX8888).copy()
        if pos > 0:
            del self.buf[:pos]
        if not image.isNull():
            self.frameReady.emit(image, frame_seq)

    # --- client -> kernel messages (20 bytes each) --------------------------
    def _send(self, data: bytes) -> None:
        if self.sock is None:
            return
        try:
            self.sock.sendall(data)
        except OSError:
            self._drop()

    def send_pointer(self, x: float, y: float, buttons: int) -> None:
        self._send(struct.pack("<IffII", K_PANEL_POINTER, x, y, buttons, 0))

    def send_key(self, page: int, usage: int, down: bool) -> None:
        self._send(struct.pack("<IIIII", K_PANEL_KEY, page, usage, 1 if down else 0, 0))

    def send_wheel(self, distance: float) -> None:
        self._send(struct.pack("<IfIII", K_PANEL_WHEEL, distance, 0, 0, 0))

    def send_touch(self, finger: int, phase: int, x: float, y: float) -> None:
        self._send(struct.pack("<IIIff", K_PANEL_TOUCH, finger, phase, x, y))


def _hid_usage(key: int) -> int:
    """Qt key -> USB HID keyboard usage (page 7), 0: none."""
    if QtCore.Qt.Key.Key_A <= key <= QtCore.Qt.Key.Key_Z:
        return 0x04 + (key - QtCore.Qt.Key.Key_A)
    if QtCore.Qt.Key.Key_1 <= key <= QtCore.Qt.Key.Key_9:
        return 0x1E + (key - QtCore.Qt.Key.Key_1)
    if QtCore.Qt.Key.Key_F1 <= key <= QtCore.Qt.Key.Key_F12:
        return 0x3A + (key - QtCore.Qt.Key.Key_F1)
    table = {
        QtCore.Qt.Key.Key_0: 0x27, QtCore.Qt.Key.Key_Return: 0x28, QtCore.Qt.Key.Key_Enter: 0x28,
        QtCore.Qt.Key.Key_Escape: 0x29, QtCore.Qt.Key.Key_Backspace: 0x2A, QtCore.Qt.Key.Key_Tab: 0x2B,
        QtCore.Qt.Key.Key_Backtab: 0x2B, QtCore.Qt.Key.Key_Space: 0x2C, QtCore.Qt.Key.Key_Minus: 0x2D,
        QtCore.Qt.Key.Key_Equal: 0x2E, QtCore.Qt.Key.Key_BracketLeft: 0x2F, QtCore.Qt.Key.Key_BracketRight: 0x30,
        QtCore.Qt.Key.Key_Backslash: 0x31, QtCore.Qt.Key.Key_Semicolon: 0x33, QtCore.Qt.Key.Key_Apostrophe: 0x34,
        QtCore.Qt.Key.Key_QuoteLeft: 0x35, QtCore.Qt.Key.Key_Comma: 0x36, QtCore.Qt.Key.Key_Period: 0x37,
        QtCore.Qt.Key.Key_Slash: 0x38, QtCore.Qt.Key.Key_Delete: 0x4C, QtCore.Qt.Key.Key_Home: 0x4A,
        QtCore.Qt.Key.Key_End: 0x4D, QtCore.Qt.Key.Key_PageUp: 0x4B, QtCore.Qt.Key.Key_PageDown: 0x4E,
        QtCore.Qt.Key.Key_Right: 0x4F, QtCore.Qt.Key.Key_Left: 0x50, QtCore.Qt.Key.Key_Down: 0x51,
        QtCore.Qt.Key.Key_Up: 0x52, QtCore.Qt.Key.Key_Control: 0xE0, QtCore.Qt.Key.Key_Shift: 0xE1,
        QtCore.Qt.Key.Key_Alt: 0xE2, QtCore.Qt.Key.Key_Meta: 0xE3,
    }
    return int(table.get(key, 0))


class ScreenView(QtWidgets.QWidget):
    """Shows the guest picture (kept aspect) and forwards pointer/keyboard/wheel input."""

    filesDropped = QtCore.Signal(list)

    def __init__(self, link: PanelLink, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.link = link
        self.image = QtGui.QImage()
        self.on = True
        self.placeholder = ""
        self.inside = False
        self.cursor_hidden = False
        self.keys_down: set[int] = set()
        self.swap_alt_cmd = False
        self.natural_scroll = True
        self.overlay: QtWidgets.QWidget | None = None
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setMinimumSize(320, 200)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def set_overlay(self, widget: QtWidgets.QWidget) -> None:
        self.overlay = widget
        widget.setParent(self)
        self._place_overlay()

    def _place_overlay(self) -> None:
        if self.overlay is not None:
            self.overlay.adjustSize()
            self.overlay.move((self.width() - self.overlay.width()) // 2, 10)
            self.overlay.raise_()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._place_overlay()

    # --- picture ------------------------------------------------------------
    def setFrame(self, image: QtGui.QImage) -> None:
        self.image = image
        self.update()

    def setPower(self, on: bool) -> None:
        self.on = on
        self.sync_cursor()
        self.update()

    def clear(self) -> None:
        self.image = QtGui.QImage()
        self.inside = False
        self.sync_cursor()
        self.update()

    def setPlaceholder(self, text: str) -> None:
        self.placeholder = text
        self.update()

    def pictureRect(self) -> QtCore.QRectF:
        if self.image.isNull():
            return QtCore.QRectF()
        img = QtCore.QSizeF(self.image.size())
        sz = img.scaled(QtCore.QSizeF(self.size()), QtCore.Qt.AspectRatioMode.KeepAspectRatio)
        return QtCore.QRectF((self.width() - sz.width()) / 2, (self.height() - sz.height()) / 2,
                             sz.width(), sz.height())

    def sync_cursor(self) -> None:
        hide = (not self.image.isNull()) and self.on and self.inside
        if hide == self.cursor_hidden:
            return
        self.cursor_hidden = hide
        if hide:
            self.setCursor(QtCore.Qt.CursorShape.BlankCursor)
        else:
            self.unsetCursor()

    def paintEvent(self, _e) -> None:
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor("#000000"))
        if self.image.isNull():
            if self.placeholder:
                p.setPen(QtGui.QColor("#8f9aab"))
                p.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, self.placeholder)
            return
        if not self.on:
            return
        r = self.pictureRect()
        if round(r.width()) == self.image.width() and round(r.height()) == self.image.height():
            p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, False)
            p.drawImage(QtCore.QPointF(r.x(), r.y()), self.image)
        else:
            p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawImage(r, self.image)

    # --- input --------------------------------------------------------------
    def _pointer(self, e: QtGui.QMouseEvent) -> None:
        r = self.pictureRect()
        if r.isEmpty():
            return
        buttons = 0
        if e.buttons() & QtCore.Qt.MouseButton.LeftButton:
            buttons |= POINTER_LEFT
        if e.buttons() & QtCore.Qt.MouseButton.RightButton:
            buttons |= POINTER_RIGHT
        if e.buttons() & QtCore.Qt.MouseButton.MiddleButton:
            buttons |= POINTER_MIDDLE
        pos = e.position()
        on = r.contains(pos)
        if not on and not (self.inside and buttons):
            self.inside = False
            self.sync_cursor()
            return
        self.inside = True
        self.sync_cursor()
        x = min(1.0, max(0.0, (pos.x() - r.x()) / r.width()))
        y = min(1.0, max(0.0, (pos.y() - r.y()) / r.height()))
        self.link.send_pointer(x, y, buttons)

    def mousePressEvent(self, e) -> None:
        self.setFocus()
        self._pointer(e)

    def mouseMoveEvent(self, e) -> None:
        self._pointer(e)

    def mouseReleaseEvent(self, e) -> None:
        self._pointer(e)

    def wheelEvent(self, e) -> None:
        dy = e.angleDelta().y()
        dist = (-dy if self.natural_scroll else dy) / 12.0
        self.link.send_wheel(float(dist))

    def _key(self, e: QtGui.QKeyEvent, down: bool) -> None:
        if e.isAutoRepeat():
            return
        key = e.key()
        if self.swap_alt_cmd:
            if key == QtCore.Qt.Key.Key_Alt:
                key = QtCore.Qt.Key.Key_Meta
            elif key == QtCore.Qt.Key.Key_Meta:
                key = QtCore.Qt.Key.Key_Alt
        usage = _hid_usage(key)
        if not usage:
            return
        if down:
            self.keys_down.add(usage)
        else:
            self.keys_down.discard(usage)
        self.link.send_key(0x07, usage, down)

    def keyPressEvent(self, e) -> None:
        self._key(e, True)

    def keyReleaseEvent(self, e) -> None:
        self._key(e, False)

    def focusOutEvent(self, e) -> None:
        for usage in list(self.keys_down):
            self.link.send_key(0x07, usage, False)
        self.keys_down.clear()
        self.inside = False
        self.sync_cursor()
        super().focusOutEvent(e)

    def leaveEvent(self, e) -> None:
        self.inside = False
        self.sync_cursor()
        super().leaveEvent(e)

    def focusNextPrevChild(self, _next: bool) -> bool:
        return False

    # --- files dragged from the host desktop onto the guest picture ---------
    @staticmethod
    def _local_files(mime: QtCore.QMimeData) -> list[str]:
        if not mime.hasUrls():
            return []
        return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]

    def dragEnterEvent(self, e: QtGui.QDragEnterEvent) -> None:
        if self._local_files(e.mimeData()):
            e.setDropAction(QtCore.Qt.DropAction.CopyAction)
            e.accept()

    def dragMoveEvent(self, e: QtGui.QDragMoveEvent) -> None:
        if self._local_files(e.mimeData()):
            e.setDropAction(QtCore.Qt.DropAction.CopyAction)
            e.accept()

    def dropEvent(self, e: QtGui.QDropEvent) -> None:
        paths = self._local_files(e.mimeData())
        if not paths:
            return
        e.setDropAction(QtCore.Qt.DropAction.CopyAction)
        e.accept()
        self.filesDropped.emit(paths)
