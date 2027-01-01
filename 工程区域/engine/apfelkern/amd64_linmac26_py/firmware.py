# SPDX-License-Identifier: GPL-3.0-or-later
"""macOS 26 installer facts, verification, local import and online download threads."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys

from PySide6 import QtCore

from . import edition

MACOS_VERSION = "26.7.3"
MACOS_BUILD = "25G342"
MACOS_VERSION_TEXT = "26.7.3（25G342）"
MACOS_DEVICE = "MacBook Air（x86_64 桌面版）"
INSTALLER_FILE_NAME = "InstallAssistant.pkg"
INSTALLER_SIZE = 18388869343
INSTALLER_SHA256 = "3d9551b7a18c1fa2f86e7002a132ec3db34d7915fa842cb1e890480b51be4ef3"
INSTALLER_URL = ("https://swcdn.apple.com/content/downloads/02/21/142-54128-A_OWMUBNYT6S/"
                 "xlorkwl2msc8dgn34ayr8dk2jm8xka68z3/InstallAssistant.pkg")

_CHUNK = 4 * 1024 * 1024


def fetch_script() -> str:
    """Locate fetch_pkg.py: bundled inside the package when installed, else the source tree."""
    pkg = str(edition.package_dir())
    apf = edition.apfelkern_dir()
    cands = [
        os.path.join(pkg, "scripts", "fetch_pkg.py"),
        os.path.join(str(apf), "scripts", "fetch_pkg.py"),
        os.path.join(str(apf.parent.parent), "scripts", "fetch_pkg.py"),
    ]
    for c in cands:
        if os.path.isfile(c):
            return c
    return ""


def sha256_file(path: str, status_cb=None, abort: dict | None = None) -> tuple[str, str]:
    """Hash a file in chunks; returns (hexdigest, error). status_cb(done, total)."""
    try:
        total = os.path.getsize(path)
    except OSError as e:
        return "", str(e)
    h = hashlib.sha256()
    done = 0
    try:
        with open(path, "rb") as f:
            while True:
                if abort is not None and abort.get("cancel"):
                    return "", edition.tr("已取消", "Cancelled")
                chunk = f.read(_CHUNK)
                if not chunk:
                    break
                h.update(chunk)
                done += len(chunk)
                if status_cb is not None:
                    status_cb(done, total)
    except OSError as e:
        return "", str(e)
    return h.hexdigest(), ""


def verify_installer(path: str, status_cb=None, abort: dict | None = None) -> tuple[bool, str]:
    """Check the installer's exact size and SHA-256 against the known macOS 26 package."""
    try:
        size = os.path.getsize(path)
    except OSError as e:
        return False, str(e)
    if size != INSTALLER_SIZE:
        return False, edition.tr("系统包大小不符（应为 %1 字节，实际 %2 字节）",
                                 "Installer size mismatch (expected %1 bytes, got %2)").replace(
            "%1", str(INSTALLER_SIZE)).replace("%2", str(size))
    hexdigest, err = sha256_file(path, status_cb, abort)
    if err:
        return False, err
    if hexdigest.lower() != INSTALLER_SHA256.lower():
        return False, edition.tr("系统包 SHA-256 校验失败", "Installer SHA-256 mismatch")
    return True, ""


class ImportThread(QtCore.QThread):
    """Verify and copy a local InstallAssistant.pkg into the application data folder."""
    progress = QtCore.Signal(int)
    status = QtCore.Signal(str)
    done = QtCore.Signal(str)
    failed = QtCore.Signal(str)

    def __init__(self, source: str, dest: str, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.source = source
        self.dest = dest
        self._abort = {"cancel": False}

    def cancel(self) -> None:
        self._abort["cancel"] = True

    def run(self) -> None:
        try:
            total = os.path.getsize(self.source)
        except OSError as e:
            self.failed.emit(str(e))
            return
        if total != INSTALLER_SIZE:
            self.failed.emit(edition.tr("系统包大小不符（应为 %1 字节，实际 %2 字节）",
                                        "Installer size mismatch (expected %1 bytes, got %2)").replace(
                "%1", str(INSTALLER_SIZE)).replace("%2", str(total)))
            return
        tmp = self.dest + ".part"
        h = hashlib.sha256()
        copied = 0
        try:
            os.makedirs(os.path.dirname(self.dest), exist_ok=True)
            self.status.emit(edition.tr("正在校验并复制到应用数据目录…",
                                        "Verifying and copying into the application data folder…"))
            with open(self.source, "rb") as src, open(tmp, "wb") as dst:
                while True:
                    if self._abort["cancel"]:
                        raise InterruptedError(edition.tr("已取消", "Cancelled"))
                    chunk = src.read(_CHUNK)
                    if not chunk:
                        break
                    dst.write(chunk)
                    h.update(chunk)
                    copied += len(chunk)
                    self.progress.emit(int(copied * 100 / total) if total else 0)
            if h.hexdigest().lower() != INSTALLER_SHA256.lower():
                raise ValueError(edition.tr("系统包 SHA-256 校验失败", "Installer SHA-256 mismatch"))
            os.replace(tmp, self.dest)
            self.done.emit(self.dest)
        except (OSError, ValueError, InterruptedError) as e:
            try:
                os.remove(tmp)
            except OSError:
                pass
            self.failed.emit(str(e))


class DownloadThread(QtCore.QThread):
    """Run the multi-connection Range downloader, then verify and place the package."""
    progress = QtCore.Signal(int)    # 0..100; -1 while indeterminate
    status = QtCore.Signal(str)
    done = QtCore.Signal(str)
    failed = QtCore.Signal(str)

    def __init__(self, dest: str, workers: int = 6, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.dest = dest
        self.workers = max(1, min(16, workers))
        self._proc: subprocess.Popen | None = None
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()

    def run(self) -> None:
        script = fetch_script()
        if not script:
            self.failed.emit(edition.tr("找不到下载脚本 fetch_pkg.py", "Download script fetch_pkg.py not found"))
            return
        out = self.dest + ".download"
        if os.path.exists(out):
            try:
                ok, why = verify_installer(out)
                if ok:
                    os.replace(out, self.dest)
                    self.done.emit(self.dest)
                    return
            except OSError:
                pass
        os.makedirs(os.path.dirname(self.dest), exist_ok=True)
        self.status.emit(edition.tr("正在连接 Apple…", "Connecting to Apple…"))
        self.progress.emit(-1)
        cmd = [sys.executable, script, "--url", INSTALLER_URL, "--out", out,
               "--size", str(INSTALLER_SIZE), "--workers", str(self.workers), "--chunks", "64"]
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                          text=True, bufsize=1)
        except OSError as e:
            self.failed.emit(str(e))
            return
        assert self._proc.stdout is not None
        tail = ""
        for line in self._proc.stdout:
            line = line.strip()
            if line:
                tail = line
                m = re.search(r"\((\d+\.\d+)%\)", line)
                if m:
                    self.progress.emit(int(float(m.group(1))))
                self.status.emit(line[:160])
        rc = self._proc.wait()
        self._proc = None
        if self._cancel:
            self.failed.emit(edition.tr("已取消（分块保留，可再次继续）", "Cancelled (chunks kept for resume)"))
            return
        if rc != 0:
            self.failed.emit(tail or edition.tr("下载失败", "Download failed"))
            return
        self.status.emit(edition.tr("正在校验系统包…", "Verifying the installer…"))
        self.progress.emit(-1)

        def on_hash(done: int, total: int) -> None:
            if total:
                self.progress.emit(int(done * 100 / total))

        ok, why = verify_installer(out, on_hash, {"cancel": self._cancel})
        if not ok:
            self.failed.emit(why)
            return
        try:
            os.replace(out, self.dest)
        except OSError as e:
            self.failed.emit(str(e))
            return
        self.done.emit(self.dest)
