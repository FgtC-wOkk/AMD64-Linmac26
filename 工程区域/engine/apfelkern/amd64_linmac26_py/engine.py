# SPDX-License-Identifier: GPL-3.0-or-later
"""Locating and running the engine processes (ikernel, gpu-host)."""

from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import time

from PySide6 import QtCore

from . import edition
from .config import HostConfig


def _is_exec(path: str) -> bool:
    return bool(path) and os.path.isfile(path) and os.access(path, os.X_OK)


def _kernel_processes(kernel_path: str, own_pid: int) -> list[tuple[int, bool]]:
    """(pid, is_main) for every live process running this kernel executable.

    ikernel forks each guest process as an ordinary Linux process with the same executable,
    and every guest calls setsid() so its process group and session are its own.  A main
    kernel process keeps a command line (--scratch ...); guest processes have an empty one.
    """
    want = os.path.realpath(kernel_path) if kernel_path else ""
    if not want:
        return []
    out: list[tuple[int, bool]] = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        if pid <= 1 or pid == own_pid:
            continue
        try:
            with open(f"/proc/{pid}/status", "r", encoding="ascii", errors="ignore") as f:
                tgid = 0
                for line in f:
                    if line.startswith("Tgid:"):
                        tgid = int(line.split()[1])
                        break
            if tgid != pid:
                continue
            exe = os.readlink(f"/proc/{pid}/exe")
            if exe.endswith(" (deleted)"):
                exe = exe[: -len(" (deleted)")]
            if exe != want:
                continue
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                is_main = bool(f.read(1))
        except (OSError, ValueError):
            continue
        out.append((pid, is_main))
    return out


def find_helper(name: str) -> str:
    """Locate a helper binary: AMD64_LINMAC26_LIBEXEC, installed libexec, then dev builds."""
    cands: list[str] = []
    env = os.environ.get("AMD64_LINMAC26_LIBEXEC") or os.environ.get("ILINUXAMD_LIBEXEC", "")
    if env:
        cands.append(os.path.join(env, name))
    cands.append(os.path.join("/usr/lib", edition.PACKAGE_NAME, "libexec", name))
    apf = edition.apfelkern_dir()
    engine = apf.parent
    cands += [
        str(apf / "build" / "kernel" / name),
        str(apf / "build" / "guest-session" / name),
        str(apf / "build" / name),
        str(apf / "build" / "host" / name),
        str(engine / "gpu-host" / "bin" / name),
        str(engine / "gpu-host" / name),
        str(apf / name),
    ]
    for c in cands:
        if _is_exec(c):
            return os.path.abspath(c)
    return ""


def _choose_free_port(base: int) -> int:
    for delta in range(30):
        p = base + delta
        if p > 65535:
            break
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", p))
            return p
        except OSError:
            continue
        finally:
            s.close()
    return base


class HostEngine(QtCore.QObject):
    started = QtCore.Signal(int)          # panel port
    failed = QtCore.Signal(str)           # human-readable reason
    finished = QtCore.Signal(int, bool)   # code, signalled (code>0 => -code is signal number)

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.kernel: subprocess.Popen | None = None
        self.gpu: subprocess.Popen | None = None
        self.kernel_path = ""
        self.port = 0
        self.gpu_socket = ""
        self._log = None
        self._gpu_log = None
        self._poll = QtCore.QTimer(self)
        self._poll.setInterval(150)
        self._poll.timeout.connect(self._poll_kernel)

    @property
    def running(self) -> bool:
        return self.kernel is not None and self.kernel.poll() is None

    def start(self, config: HostConfig, kernel_override: str = "", stub_demo: bool = False,
              allow_gpu: bool = True) -> bool:
        if self.running:
            self.stop()
        kernel = kernel_override or find_helper("ikernel")
        if not _is_exec(kernel):
            self.failed.emit(edition.tr("找不到可执行的内核 ikernel，请检查安装包或重新安装。",
                                        "The ikernel binary was not found; check the installation."))
            return False
        root = config.effective_root()
        is_stub = kernel.endswith("ikernel-stub")
        if not is_stub and not os.path.isfile(os.path.join(root, "sbin", "launchd")):
            self.failed.emit(edition.tr("尚未准备 macOS 系统", "The macOS system is not prepared yet"))
            return False

        scratch = os.path.join(edition.data_dir(), "boot")
        shutil.rmtree(scratch, ignore_errors=True)
        os.makedirs(scratch, exist_ok=True)
        self.port = _choose_free_port(config.effective_port())
        args = [kernel, "--scratch", scratch, "--root", root,
                "--panel-port", str(self.port), "--panel", config.panel]
        if config.refresh > 0:
            args += ["--refresh", str(config.refresh)]
        if config.log_cats:
            args += ["--log", ",".join(config.log_cats)]
        share_place = "/Users/darwin/Desktop/Shared"
        if not is_stub and os.path.isdir(root):
            if config.share and os.path.isdir(config.share):
                args += ["--share", config.share, share_place]
            else:
                try:
                    os.rmdir(os.path.join(root, share_place.lstrip("/")))
                except OSError:
                    pass

        logs_dir = os.path.join(edition.data_dir(), "logs")
        os.makedirs(logs_dir, exist_ok=True)
        log_path = os.path.join(logs_dir, "kernel-boot.log")
        need_gpu = config.gpu and allow_gpu and not is_stub and _is_exec(find_helper("gpu-host"))
        if need_gpu:
            self.gpu_socket = f"@amd64-linmac26-gpu-{os.getpid()}"
            gpu_bin = find_helper("gpu-host")
            try:
                self._gpu_log = open(log_path, "ab", buffering=0)
                self.gpu = subprocess.Popen([gpu_bin, self.gpu_socket],
                                            stdout=self._gpu_log, stderr=subprocess.STDOUT,
                                            stdin=subprocess.DEVNULL, start_new_session=True)
            except OSError:
                self.gpu = None
            if self.gpu is not None:
                needle = self.gpu_socket.encode()
                up = False
                for _ in range(200):
                    if self.gpu.poll() is not None:
                        break
                    try:
                        with open("/proc/net/unix", "rb") as f:
                            if needle in f.read():
                                up = True
                                break
                    except OSError:
                        pass
                    time.sleep(0.05)
                if up:
                    args += ["--gpu", self.gpu_socket]
                else:
                    self._stop_gpu()

        args.append("/sbin/launchd")
        self.kernel_path = os.path.abspath(kernel)
        self._kill_instance(kernel, only_orphans=True)
        try:
            self._log = open(log_path, "wb", buffering=0)
            self._log.write(f"AMD64 Linmac26 {edition.VERSION} start kernel: {' '.join(args)}\n".encode())
            self.kernel = subprocess.Popen(args, stdout=self._log, stderr=subprocess.STDOUT,
                                           stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            self.failed.emit(str(e))
            self.stop()
            return False
        self._poll.start()
        self.started.emit(self.port)
        return True

    def _stop_proc(self, proc: subprocess.Popen | None, wait_s: float = 2.0) -> None:
        if proc is None:
            return
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except OSError:
                pass
            try:
                proc.wait(timeout=wait_s)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass

    def _stop_gpu(self) -> None:
        self._stop_proc(self.gpu)
        self.gpu = None
        self.gpu_socket = ""
        if self._gpu_log is not None:
            try:
                self._gpu_log.close()
            except OSError:
                pass
            self._gpu_log = None

    def _kill_instance(self, kernel_path: str, rounds: int = 3, only_orphans: bool = False) -> None:
        """Kill guest processes that outlive the kernel (each guest is its own session).

        With only_orphans=True (used before starting a new kernel) nothing is touched while
        another main kernel process is alive, so a second running instance is left alone.
        """
        for _ in range(rounds):
            procs = _kernel_processes(kernel_path, os.getpid())
            if only_orphans and any(is_main for _, is_main in procs):
                return
            if not procs:
                return
            for pid, _is_main in procs:
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            time.sleep(0.15)

    def stop(self) -> None:
        self._poll.stop()
        self._stop_proc(self.kernel)
        self.kernel = None
        self._stop_gpu()
        self._kill_instance(self.kernel_path)
        if self._log is not None:
            try:
                self._log.close()
            except OSError:
                pass
            self._log = None

    def _poll_kernel(self) -> None:
        if self.kernel is None:
            self._poll.stop()
            return
        rc = self.kernel.poll()
        if rc is None:
            return
        self._poll.stop()
        self.kernel = None
        self._stop_gpu()
        self._kill_instance(self.kernel_path)
        if self._log is not None:
            try:
                self._log.close()
            except OSError:
                pass
            self._log = None
        self.finished.emit(abs(rc), rc < 0)
