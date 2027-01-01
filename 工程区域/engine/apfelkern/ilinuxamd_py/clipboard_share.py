# SPDX-License-Identifier: GPL-3.0-or-later
"""Text clipboard sharing with the guest through the session's Apfelkern cache files."""

from __future__ import annotations

import os

from PySide6 import QtCore, QtGui, QtWidgets

K_MOST = 1 << 20


class ClipboardShare(QtCore.QObject):
    shared = QtCore.Signal(bool, int)  # to_guest, bytes

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.folder = ""
        self.last = ""
        self.watcher = QtCore.QFileSystemWatcher(self)
        self.watcher.directoryChanged.connect(self._from_guest)
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.clipboard().dataChanged.connect(self._from_host)

    @staticmethod
    def folder_in(root: str) -> str:
        return os.path.join(root, "Users", "darwin", "Library", "Caches", "Apfelkern")

    def start(self, folder: str) -> None:
        self.stop()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            return
        self.folder = folder
        for name in ("to-guest", "to-host"):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass
        self.last = ""
        self.watcher.addPath(folder)
        self._from_host()

    def stop(self) -> None:
        if not self.folder:
            return
        self.watcher.removePath(self.folder)
        for name in ("to-guest", "to-host"):
            try:
                os.remove(os.path.join(self.folder, name))
            except OSError:
                pass
        self.folder = ""

    def _clipboard(self) -> QtGui.QClipboard | None:
        app = QtWidgets.QApplication.instance()
        return app.clipboard() if app is not None else None

    def _from_host(self) -> None:
        if not self.folder:
            return
        cb = self._clipboard()
        if cb is None:
            return
        text = cb.text()
        if not text or text == self.last:
            return
        data = text.encode("utf-8")
        if len(data) > K_MOST:
            return
        part = os.path.join(self.folder, "to-guest.part")
        name = os.path.join(self.folder, "to-guest")
        try:
            with open(part, "wb") as f:
                os.chmod(part, 0o600)
                f.write(data)
            os.replace(part, name)
            os.chmod(name, 0o600)
        except OSError:
            try:
                os.remove(part)
            except OSError:
                pass
            return
        self.last = text
        self.shared.emit(True, len(data))

    def _from_guest(self, *_args) -> None:
        if not self.folder:
            return
        name = os.path.join(self.folder, "to-host")
        try:
            with open(name, "rb") as f:
                data = f.read(K_MOST + 1)
            os.remove(name)
        except OSError:
            return
        if not data or len(data) > K_MOST:
            return
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return
        if text == self.last:
            return
        self.last = text
        cb = self._clipboard()
        if cb is not None:
            cb.setText(text)
        self.shared.emit(False, len(data))
