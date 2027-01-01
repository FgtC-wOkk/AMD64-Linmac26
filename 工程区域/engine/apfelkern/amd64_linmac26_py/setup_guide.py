# SPDX-License-Identifier: GPL-3.0-or-later
"""First-run setup guide (welcome, device check, graphics, background, firmware, first start)."""

from __future__ import annotations

import glob
import os
import platform
import shutil
import subprocess
import threading

from PySide6 import QtCore, QtGui, QtWidgets

from . import edition, firmware, icons, system_components, widgets
from .config import HostConfig
from .engine import find_helper

STEP_WELCOME, STEP_DEVICE, STEP_GPU, STEP_BACKGROUND, STEP_FIRMWARE, STEP_FIRSTBOOT = range(6)
STEP_COUNT = 6


_PREP_STAGES = {
    "system": ("正在解包系统", "Unpacking the system"),
    "links": ("正在建立系统链接", "Making the links of the system"),
    "cryptex": ("正在解包系统组件", "Unpacking the system components"),
    "cache": ("正在准备共享缓存", "Preparing the shared cache"),
    "registry": ("正在生成硬件描述", "Generating the hardware description"),
    "data": ("正在建立数据卷", "Making the data volume"),
    "session": ("正在安装会话组件", "Installing the session component"),
}


class PrepareThread(QtCore.QThread):
    """Run `fwprep intel -root <root>.part -session <apfelkern-session> <pkg>` and move the
    prepared root into place, then install the guest GPU bundle."""
    progress = QtCore.Signal(int)  # 0..100; -1 means busy/unknown
    stage = QtCore.Signal(str)
    detail = QtCore.Signal(str)
    done = QtCore.Signal(str)
    failed = QtCore.Signal(str)

    def __init__(self, root: str, fwprep: str, session: str, pkg: str, log_dir: str,
                 parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.root = root
        self.part_root = root + ".part"
        self.fwprep = fwprep
        self.session = session
        self.pkg = pkg
        self.log_path = os.path.join(log_dir, "prepare.log")

    def run(self) -> None:
        shutil.rmtree(self.part_root, ignore_errors=True)
        os.makedirs(os.path.dirname(self.part_root), exist_ok=True)
        os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
        errors = ""
        rc = -1
        try:
            with open(self.log_path, "a", encoding="utf-8") as log:
                log.write("=== fwprep intel ===\n")
                log.flush()
                proc = subprocess.Popen(
                    [self.fwprep, "intel", "-root", self.part_root, "-session", self.session, self.pkg],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
                assert proc.stdout is not None and proc.stderr is not None
                for line in proc.stdout:
                    words = line.strip().split()
                    if len(words) == 2 and words[0] == "step":
                        zh, en = _PREP_STAGES.get(words[1], ("正在准备…", "Preparing…"))
                        self.stage.emit(edition.tr(zh, en))
                        self.progress.emit(-1)
                        self.detail.emit("")
                    elif len(words) == 3 and words[0] == "progress":
                        try:
                            a, b = int(words[1]), int(words[2])
                        except ValueError:
                            continue
                        if b > 0:
                            self.progress.emit(max(0, min(1000, a * 1000 // b)) * 100 // 1000)
                            self.detail.emit(f"{_human_bytes(a)} / {_human_bytes(b)}")
                        else:
                            self.detail.emit(edition.tr("已处理 %s", "Processed %s") % _human_bytes(a))
                    elif line.strip():
                        self.detail.emit(line.strip()[:160])
                err = proc.stderr.read()
                if err:
                    errors = err[-4000:]
                    log.write(err)
                rc = proc.wait()
            if rc == 0 and not os.path.exists(self.root):
                if os.path.exists(self.part_root):
                    try:
                        os.rename(self.part_root, self.root)
                    except OSError:
                        shutil.move(self.part_root, self.root)
                if os.path.isfile(os.path.join(self.root, "sbin", "launchd")):
                    system_components.ensure_gpu_bundle(self.root)
                    self.done.emit(self.root)
                    return
            shutil.rmtree(self.part_root, ignore_errors=True)
            self.failed.emit(errors.strip()[-500:] or edition.tr(
                "fwprep 异常退出（退出码 {n}）", "fwprep failed (exit code {n})").format(n=rc))
        except OSError as e:
            self.failed.emit(str(e))


def _human_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024.0
    return f"{n} B"


class SetupGuide(QtWidgets.QWidget):
    launchRequested = QtCore.Signal()

    def __init__(self, config: HostConfig, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.step = STEP_WELCOME
        self._import_thread: firmware.ImportThread | None = None
        self._download_thread: firmware.DownloadThread | None = None
        self._prep_thread: PrepareThread | None = None

        root = widgets.vbox(self, spacing=0)
        top = QtWidgets.QWidget()
        top_lay = QtWidgets.QVBoxLayout(top)
        top_lay.setContentsMargins(28, 20, 28, 14)
        top_lay.setSpacing(6)
        row = widgets.hbox(spacing=10)
        self.title_label = widgets.label("AMD64 Linmac26", "muted")
        self.step_label = widgets.label("", "stepLabel")
        row.addWidget(self.title_label)
        row.addStretch(1)
        row.addWidget(self.step_label)
        top_lay.addLayout(row)
        top_lay.addWidget(widgets.separator())
        root.addWidget(top)

        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(self._page_welcome())
        self.stack.addWidget(self._page_device())
        self.stack.addWidget(self._page_gpu())
        self.stack.addWidget(self._page_background())
        self.stack.addWidget(self._page_firmware())
        self.stack.addWidget(self._page_firstboot())
        root.addWidget(self.stack, 1)

        bottom = QtWidgets.QWidget()
        bot_lay = QtWidgets.QHBoxLayout(bottom)
        bot_lay.setContentsMargins(28, 12, 28, 18)
        self.back_btn = widgets.button(edition.tr("上一步", "Back"), "ghost", "back", self.back)
        self.next_btn = widgets.button(edition.tr("下一步", "Next"), "primary", handler=self.next)
        self.next_btn.setMinimumWidth(120)
        bot_lay.addWidget(self.back_btn)
        bot_lay.addStretch(1)
        bot_lay.addWidget(self.next_btn)
        root.addWidget(bottom)

        self.set_step(STEP_WELCOME)

    # --- pages --------------------------------------------------------------
    def _page_welcome(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage(margins=(28, 24, 28, 24), spacing=16)
        hero = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(hero)
        lay.setContentsMargins(0, 12, 0, 12)
        lay.setSpacing(10)
        logo = QtWidgets.QLabel()
        logo.setPixmap(icons.raw_pixmap("logo", 88))
        logo.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(logo)
        t = widgets.label(edition.tr("欢迎使用 AMD64 Linmac26", "Welcome to AMD64 Linmac26"), "heroTitle")
        t.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(t)
        sub = widgets.label(
            edition.tr("在普通 Linux 桌面窗口里原生运行 x86_64 macOS 26 用户态",
                       "Run the x86_64 macOS 26 userland natively in a Linux desktop window"),
            "heroSub", wrap=True)
        sub.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(sub)
        page.body.addWidget(hero)

        card = widgets.Card()
        card.body.addWidget(widgets.label(edition.tr("接下来会检查以下几项", "What comes next"), "sectionTitle"))
        for zh, en in [
            ("设备检查：处理器架构、指令集与图形环境是否满足要求",
             "Device check: CPU architecture, instruction sets and graphics environment"),
            ("图形与后台：选择是否启用 GPU 加速（Metal 合成 / Liquid Glass）",
             "Graphics and background: choose GPU acceleration (Metal compositor / Liquid Glass)"),
            ("macOS 26 固件：导入 Apple 的系统包文件，或在线获取",
             "macOS 26 firmware: import Apple's installer package or fetch it online"),
            ("首次启动：准备完成后直接进入 macOS 26 桌面",
             "First start: enter the macOS 26 desktop once preparation finishes"),
        ]:
            row = widgets.hbox(spacing=8)
            dot = widgets.label("•", "muted")
            row.addWidget(dot)
            row.addWidget(widgets.label(edition.tr(zh, en), "rowLabel", wrap=True), 1)
            card.body.addLayout(row)
        card.body.addWidget(widgets.label(
            edition.tr("AMD64 Linmac26 不包含任何 Apple 固件或系统镜像；系统包仅限在符合 Apple 许可的范围内私用。",
                       "AMD64 Linmac26 contains no Apple firmware or system images; use the installer only under Apple's terms."),
            "caption", wrap=True))
        page.body.addWidget(card)
        page.body.addStretch(1)
        return page

    def _device_row(self, card: widgets.Card, title: str) -> tuple[QtWidgets.QLabel, QtWidgets.QLabel]:
        box = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addWidget(widgets.label(title, "rowLabel"))
        val = widgets.label("", "rowHint", wrap=True)
        lay.addWidget(val)
        badge = widgets.badge("…", "muted")
        lay.addWidget(badge, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
        row = widgets.hbox(spacing=14)
        row.addWidget(box, 1)
        row.addWidget(badge, 0, QtCore.Qt.AlignmentFlag.AlignTop)
        card.body.addLayout(row)
        return badge, val

    def _check_device(self) -> None:
        cpuinfo = ""
        try:
            with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as f:
                cpuinfo = f.read()
        except OSError:
            pass
        flags = ""
        for line in cpuinfo.splitlines():
            if line.lower().startswith("flags"):
                flags = line.split(":", 1)[-1]
                break
        fset = set(flags.split())
        arch_ok = platform.machine().lower() in ("x86_64", "amd64")
        widgets.set_badge(self.b_arch, edition.tr("通过", "Passed"), "ok" if arch_ok else "bad")
        self.v_arch.setText(platform.machine() or "—")
        avx2_ok = {"avx2", "f16c"} <= fset
        widgets.set_badge(self.b_avx, edition.tr("通过", "Passed") if avx2_ok else edition.tr("缺少特性", "Missing"),
                          "ok" if avx2_ok else "bad")
        self.v_avx.setText("AVX2 / F16C: " + ("✓" if avx2_ok else "✗"))
        try:
            pages = os.sysconf("SC_PHYS_PAGES")
            page = os.sysconf("SC_PAGE_SIZE")
            mem = pages * page
            mem_ok = mem >= 6 * 1024 ** 3
            self.v_mem.setText(_human_bytes(mem))
            widgets.set_badge(self.b_mem, edition.tr("通过", "Passed") if mem_ok else edition.tr("偏小", "Low"),
                              "ok" if mem_ok else "warn")
        except (OSError, ValueError):
            self.v_mem.setText("—")
            widgets.set_badge(self.b_mem, "—", "muted")
        icds = glob.glob("/usr/share/vulkan/icd.d/*.json") + glob.glob("/etc/vulkan/icd.d/*.json")
        self.v_vulkan.setText(", ".join(os.path.basename(p) for p in icds[:3]) or edition.tr("未检测到 Vulkan ICD", "No Vulkan ICD found"))
        widgets.set_badge(self.b_vulkan, edition.tr("通过", "Passed") if icds else edition.tr("仅软件显示", "Software only"),
                          "ok" if icds else "warn")
        k = find_helper("ikernel")
        self.v_helper.setText(k or edition.tr("未找到（开发环境请用源码构建）", "Not found (build from source in a dev tree)"))
        widgets.set_badge(self.b_helper, edition.tr("通过", "Passed") if k else edition.tr("未找到", "Not found"),
                          "ok" if k else "warn")

    def _page_device(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(
            edition.tr("设备检查", "This device"),
            edition.tr("确认这台电脑满足运行 AMD64 Linmac26 的基本条件。", "Check that this computer meets AMD64 Linmac26's requirements.")))
        card = widgets.Card()
        self.b_arch, self.v_arch = self._device_row(card, edition.tr("处理器架构（需要 x86_64）", "CPU architecture (x86_64 required)"))
        self.b_avx, self.v_avx = self._device_row(card, edition.tr("指令集（需要 AVX2 与 F16C）", "Instruction sets (AVX2 and F16C required)"))
        self.b_mem, self.v_mem = self._device_row(card, edition.tr("内存（建议 8 GB 及以上）", "Memory (8 GB or more recommended)"))
        self.b_vulkan, self.v_vulkan = self._device_row(card, edition.tr("Vulkan 图形驱动", "Vulkan graphics driver"))
        self.b_helper, self.v_helper = self._device_row(card, edition.tr("引擎组件 ikernel", "Engine binary ikernel"))
        page.body.addWidget(card)
        btn = widgets.button(edition.tr("重新检测", "Check again"), icon_name="restart", handler=self._check_device)
        page.body.addWidget(btn, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
        page.body.addStretch(1)
        return page

    def _page_gpu(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(
            edition.tr("图形", "Graphics"),
            edition.tr("选择访客 macOS 的图形加速方式。", "Choose how the guest's graphics are accelerated.")))
        card = widgets.Card()
        cb = QtWidgets.QCheckBox(edition.tr("GPU 加速（Metal 合成 / Liquid Glass）",
                                           "GPU acceleration (Metal compositor / Liquid Glass)"))
        cb.setChecked(self.config.gpu)

        def toggled(on: bool) -> None:
            self.config.gpu = on
            self.config.save()
        cb.toggled.connect(toggled)
        card.body.addWidget(cb)
        card.body.addWidget(widgets.label(
            edition.tr("通过宿主机的 GPU 加速进程（reims-vgpu + metal2vulkan，经系统 Vulkan 驱动）运行访客的 Metal 图形插件，"
                       "菜单栏与程序坞的液态玻璃效果正常显示。关闭后改用软件绘制（仍可使用，但玻璃效果退化为平色）；"
                       "更改在下次启动 macOS 时生效。",
                       "Runs the guest's Metal plugin through the host's Vulkan process (reims-vgpu + metal2vulkan), "
                       "so the menu bar and Dock show Liquid Glass. Turned off, software drawing is used (flat colours); "
                       "changes take effect the next time macOS starts."),
            "rowHint", wrap=True))
        page.body.addWidget(card)
        page.body.addStretch(1)
        return page

    def _page_background(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(
            edition.tr("后台运行", "Background"),
            edition.tr("AMD64 Linmac26 关闭窗口后会停止 macOS；如需继续运行，请保持窗口打开。",
                       "Closing the window stops macOS; keep it open while you use the system.")))
        card = widgets.Card()
        card.body.addWidget(widgets.label(
            edition.tr("macOS 的进程与显示画面由宿主窗口接管：打开窗口即启动引擎，关闭窗口会结束内核及其后台进程，"
                       "已安装的系统与个人文件保持不变。",
                       "The host window carries the macOS display and drives the engine: closing the window stops the "
                       "kernel and its background processes; the installed system and your files stay untouched."),
            "rowLabel", wrap=True))
        page.body.addWidget(card)
        page.body.addStretch(1)
        return page

    def _page_firmware(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(
            edition.tr("macOS 26 固件", "macOS 26 firmware"),
            edition.tr("需要 Apple 的安装包 InstallAssistant.pkg（约 18.4 GB）。AMD64 Linmac26 不随包分发该文件。",
                       "Apple's installer package InstallAssistant.pkg (~18.4 GB) is required. AMD64 Linmac26 does not ship it.")))
        card = widgets.Card()
        self.fw_badge = widgets.badge("…", "muted")
        head = widgets.hbox(spacing=8)
        head.addWidget(widgets.label(edition.tr("系统包文件", "Installer package"), "sectionTitle"))
        head.addStretch(1)
        head.addWidget(self.fw_badge)
        card.body.addLayout(head)
        self.fw_path = widgets.label("", "rowHint", wrap=True)
        card.body.addWidget(self.fw_path)
        self.fw_detail = widgets.label("", "muted", wrap=True)
        card.body.addWidget(self.fw_detail)
        self.fw_progress = QtWidgets.QProgressBar()
        self.fw_progress.setRange(0, 100)
        self.fw_progress.setVisible(False)
        card.body.addWidget(self.fw_progress)
        btns = widgets.hbox(spacing=10)
        self.fw_import_btn = widgets.button(edition.tr("导入系统包文件…", "Import installer file…"),
                                            None, "import", self._import_firmware)
        self.fw_download_btn = widgets.button(edition.tr("从 Apple 下载…", "Download from Apple…"),
                                              None, "download", self._download_firmware)
        self.fw_prepare_btn = widgets.button(edition.tr("开始准备 macOS 26", "Prepare macOS 26"),
                                             "primary", "play", self._start_prepare)
        btns.addWidget(self.fw_import_btn)
        btns.addWidget(self.fw_download_btn)
        btns.addWidget(self.fw_prepare_btn)
        btns.addStretch(1)
        card.body.addLayout(btns)
        page.body.addWidget(card)
        page.body.addWidget(widgets.label(
            edition.tr("首次准备需要约 28 GB 可用空间（系统包约 18.4 GB + 解包后的系统约 27 GB）。",
                       "Preparation needs about 28 GB of free space (18.4 GB package + about 27 GB unpacked)."),
            "caption", wrap=True))
        page.body.addStretch(1)
        return page

    def _busy(self) -> bool:
        return any(t is not None and t.isRunning()
                   for t in (self._import_thread, self._download_thread, self._prep_thread))

    def _set_progress(self, value: int) -> None:
        self.fw_progress.setVisible(True)
        if value < 0:
            self.fw_progress.setRange(0, 0)
        else:
            self.fw_progress.setRange(0, 100)
            self.fw_progress.setValue(value)

    def _refresh_firmware(self) -> None:
        path = self.config.installer_path()
        self.fw_path.setText(path)
        has_pkg = os.path.isfile(path)
        prepared = os.path.isfile(os.path.join(self.config.effective_root(), "sbin", "launchd"))
        busy = self._busy()
        if has_pkg:
            widgets.set_badge(self.fw_badge, edition.tr("已就绪", "Ready"), "ok")
            self.fw_detail.setText(_human_bytes(os.path.getsize(path)))
        else:
            widgets.set_badge(self.fw_badge, edition.tr("尚未准备", "Not found"), "warn")
            self.fw_detail.setText(edition.tr("还没有导入系统包；可点击下方按钮导入 Apple 的 InstallAssistant.pkg。",
                                              "No installer yet; import Apple's InstallAssistant.pkg with the button below."))
        self.fw_import_btn.setEnabled(not busy)
        self.fw_download_btn.setEnabled(not busy)
        if prepared:
            self.fw_prepare_btn.setText(edition.tr("系统已准备", "System prepared"))
            self.fw_prepare_btn.setEnabled(False)
        else:
            self.fw_prepare_btn.setText(edition.tr("开始准备 macOS 26", "Prepare macOS 26"))
            self.fw_prepare_btn.setEnabled(not busy and has_pkg)

    def _import_firmware(self) -> None:
        if self._busy():
            return
        src, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, edition.tr("选择 macOS 26 系统包", "Choose the macOS 26 installer"), "",
            edition.tr("Apple 系统包 (InstallAssistant.pkg);;所有文件 (*)", "Apple installer (*.pkg);;All files (*)"))
        if not src:
            return
        dest = self.config.installer_path()
        self._set_progress(0)
        widgets.set_badge(self.fw_badge, edition.tr("正在导入…", "Importing…"), "muted")
        self.fw_import_btn.setEnabled(False)
        self.fw_download_btn.setEnabled(False)
        self.fw_prepare_btn.setEnabled(False)
        th = firmware.ImportThread(src, dest, self)
        th.progress.connect(self._set_progress)
        th.status.connect(self.fw_detail.setText)
        th.done.connect(self._import_done)
        th.failed.connect(self._import_failed)
        self._import_thread = th
        th.start()

    def _import_done(self, _dest: str) -> None:
        self.fw_progress.setVisible(False)
        self._refresh_firmware()

    def _import_failed(self, message: str) -> None:
        self.fw_progress.setVisible(False)
        widgets.set_badge(self.fw_badge, edition.tr("导入失败", "Import failed"), "bad")
        self.fw_detail.setText(message)
        self._refresh_firmware()

    def _download_firmware(self) -> None:
        if self._busy():
            return
        dest = self.config.installer_path()
        self._set_progress(-1)
        widgets.set_badge(self.fw_badge, edition.tr("正在下载…", "Downloading…"), "muted")
        self.fw_detail.setText(edition.tr("正在连接 Apple…", "Connecting to Apple…"))
        self.fw_import_btn.setEnabled(False)
        self.fw_download_btn.setEnabled(False)
        self.fw_prepare_btn.setEnabled(False)
        th = firmware.DownloadThread(dest, self.config.download_connections, self)
        th.progress.connect(self._set_progress)
        th.status.connect(self.fw_detail.setText)
        th.done.connect(self._import_done)

        def failed(message: str) -> None:
            self.fw_progress.setVisible(False)
            widgets.set_badge(self.fw_badge, edition.tr("下载失败", "Download failed"), "bad")
            self.fw_detail.setText(message)
            self._refresh_firmware()
        th.failed.connect(failed)
        self._download_thread = th
        th.start()

    def _start_prepare(self) -> None:
        if self._busy():
            return
        pkg = self.config.installer_path()
        if not os.path.isfile(pkg):
            return
        root = self.config.effective_root()
        if os.path.isfile(os.path.join(root, "sbin", "launchd")):
            self._refresh_firmware()
            return
        fwprep = find_helper("fwprep")
        session = find_helper("apfelkern-session")
        if not fwprep or not session:
            self._prepare_failed(edition.tr("缺少准备工具（fwprep 或会话程序）。请确认安装包完整。",
                                            "Preparation helpers (fwprep or apfelkern-session) are missing."))
            return
        self._set_progress(-1)
        widgets.set_badge(self.fw_badge, edition.tr("正在准备…", "Preparing…"), "muted")
        self.fw_import_btn.setEnabled(False)
        self.fw_download_btn.setEnabled(False)
        self.fw_prepare_btn.setEnabled(False)
        th = PrepareThread(root, fwprep, session, pkg, os.path.join(edition.data_dir(), "logs"), self)
        th.stage.connect(self.fw_detail.setText)
        th.detail.connect(lambda text: self.fw_detail.setText(text) if text else None)
        th.progress.connect(self._set_progress)
        th.done.connect(self._prepare_done)
        th.failed.connect(self._prepare_failed)
        self._prep_thread = th
        th.start()

    def _prepare_done(self, _root: str) -> None:
        self.fw_progress.setVisible(False)
        widgets.set_badge(self.fw_badge, edition.tr("已准备", "Prepared"), "ok")
        self._refresh_firmware()
        self._refresh_step()

    def _prepare_failed(self, message: str) -> None:
        self.fw_progress.setVisible(False)
        widgets.set_badge(self.fw_badge, edition.tr("准备失败", "Preparation failed"), "bad")
        self.fw_detail.setText(message)
        self._refresh_firmware()

    def _page_firstboot(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(
            edition.tr("首次启动", "The first start"),
            edition.tr("准备完成后点击“启动 macOS”进入桌面。", "Start macOS once the preparation is complete.")))
        card = widgets.Card()
        self.first_summary = widgets.label("", "rowLabel", wrap=True)
        card.body.addWidget(self.first_summary)
        card.body.addWidget(widgets.label(
            edition.tr("若系统尚未解包，启动时会先准备 macOS 26 系统（需等待一段时间）。",
                       "If the system is not unpacked yet, it is prepared first (this can take a while)."),
            "rowHint", wrap=True))
        page.body.addWidget(card)
        page.body.addStretch(1)
        return page

    # --- navigation ---------------------------------------------------------
    def _refresh_step(self) -> None:
        if self.step == STEP_DEVICE:
            self._check_device()
        elif self.step == STEP_FIRMWARE:
            self._refresh_firmware()
        elif self.step == STEP_FIRSTBOOT:
            root = self.config.effective_root()
            prepared = os.path.isfile(os.path.join(root, "sbin", "launchd"))
            pkg = os.path.isfile(self.config.installer_path())
            lines = [
                edition.tr("macOS 系统：%s", "macOS system: %s") % (
                    edition.tr("已准备", "prepared") if prepared else edition.tr("首次启动时准备", "to prepare on first start")),
                edition.tr("系统包：%s", "Installer: %s") % (
                    edition.tr("已就绪", "ready") if pkg else edition.tr("未导入", "not imported")),
            ]
            self.first_summary.setText("\n".join(lines))

    def set_step(self, index: int) -> None:
        self.step = max(0, min(STEP_COUNT - 1, index))
        self.stack.setCurrentIndex(self.step)
        if self.step == STEP_WELCOME:
            self.step_label.setText("")
        else:
            self.step_label.setText(edition.tr("第 %1 步，共 %2 步", "Step %1 of %2").replace("%1", str(self.step)).replace("%2", str(STEP_COUNT - 1)))
        self.back_btn.setVisible(self.step != STEP_WELCOME)
        if self.step == STEP_FIRSTBOOT:
            self.next_btn.setText(edition.tr("启动 macOS", "Start macOS"))
            self.next_btn.setIcon(icons.icon("play"))
            self.next_btn.setProperty("iconName", "play")
        elif self.step == STEP_WELCOME:
            self.next_btn.setText(edition.tr("开始设置", "Start setup"))
            self.next_btn.setIcon(QtGui.QIcon())
            self.next_btn.setProperty("iconName", "")
        else:
            self.next_btn.setText(edition.tr("下一步", "Next"))
            self.next_btn.setIcon(QtGui.QIcon())
            self.next_btn.setProperty("iconName", "")
        self._refresh_step()

    def start_flow(self, step: int = 0) -> None:
        self.set_step(step)

    def next(self) -> None:
        if self.step >= STEP_FIRSTBOOT:
            self.launchRequested.emit()
        else:
            self.set_step(self.step + 1)

    def back(self) -> None:
        self.set_step(self.step - 1)
