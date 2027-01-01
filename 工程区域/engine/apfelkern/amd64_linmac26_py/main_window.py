# SPDX-License-Identifier: GPL-3.0-or-later
"""Main window: launcher home page, setup guide page and the guest screen page."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass

from PySide6 import QtCore, QtGui, QtWidgets

from . import edition, icons, system_components, theme, widgets
from .clipboard_share import ClipboardShare
from .config import HostConfig
from .engine import HostEngine, find_helper
from .panel_link import PanelLink, ScreenView
from .settings_dialog import PAGE_KEYS, SettingsDialog
from .setup_guide import SetupGuide


def _free_name(folder: str, name: str) -> str:
    if not os.path.lexists(os.path.join(folder, name)):
        return name
    base, ext = os.path.splitext(name)
    for n in range(2, 1000):
        cand = f"{base} ({n}){ext}"
        if not os.path.lexists(os.path.join(folder, cand)):
            return cand
    return name


class ImageInstallThread(QtCore.QThread):
    """Run `fwprep app -root <root> <image>` for a dragged .dmg/.xip."""
    message = QtCore.Signal(str)
    done = QtCore.Signal()
    failed = QtCore.Signal(str)

    def __init__(self, fwprep: str, root: str, image: str, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.fwprep = fwprep
        self.root = root
        self.image = image
        self.name = os.path.basename(image)

    def run(self) -> None:
        try:
            proc = subprocess.Popen([self.fwprep, "app", "-root", self.root, self.image],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
            assert proc.stdout is not None and proc.stderr is not None
            for line in proc.stdout:
                line = line.strip()
                if line.startswith("percent "):
                    self.message.emit(edition.tr("正在安装 %s… %s%%", "Installing %s… %s%%").replace(
                        "%s", self.name, 1).replace("%s", line[8:], 1))
            err = proc.stderr.read().strip()
            rc = proc.wait()
            if rc == 0:
                self.done.emit()
            else:
                self.failed.emit(err[-400:] or f"exit {rc}")
        except OSError as e:
            self.failed.emit(str(e))


class CopyToDesktopThread(QtCore.QThread):
    done = QtCore.Signal(int)

    def __init__(self, files: list[str], desktop: str, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.files = files
        self.desktop = desktop

    def run(self) -> None:
        failed = 0
        for path in self.files:
            name = _free_name(self.desktop, os.path.basename(path))
            dst = os.path.join(self.desktop, name)
            try:
                if os.path.isdir(path):
                    shutil.copytree(path, dst, symlinks=True)
                else:
                    shutil.copy2(path, dst)
            except (OSError, shutil.Error):
                failed += 1
        self.done.emit(failed)


@dataclass
class LaunchOptions:
    kernel_override: str = ""
    stub_demo: bool = False
    no_start: bool = False
    open_settings: bool = False
    settings_page: int = 0
    guide_step: int = -1
    grab_file: str = ""
    grab_delay_ms: int = 1200


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, config: HostConfig, opts: LaunchOptions,
                 parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.opts = opts
        self.settings_dialog: SettingsDialog | None = None
        self.framed_once = False
        self.setWindowTitle(edition.PRODUCT_NAME)
        self.resize(1180, 800)
        self.setMinimumSize(860, 580)

        self.link = PanelLink(self)
        self.engine = HostEngine(self)
        self.clipboard_share = ClipboardShare(self)
        self.link.frameReady.connect(self._on_frame)
        self.link.powerChanged.connect(self._on_power)
        self.link.connectedChanged.connect(self._on_link_connected)
        self.engine.finished.connect(self._on_kernel_finished)
        self.engine.failed.connect(self._on_engine_failed)

        self.stack = QtWidgets.QStackedWidget()
        self.setCentralWidget(self.stack)
        self.home_page = self._build_home_page()
        self.guide_page = SetupGuide(self.config, self)
        self.guide_page.launchRequested.connect(self.start_system)
        self.screen_page, self.screen_view, self.handle = self._build_screen_page()
        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.guide_page)
        self.stack.addWidget(self.screen_page)
        self.statusBar().setSizeGripEnabled(False)
        self.statusBar().setVisible(False)

        self._apply_input_options()
        self._initial_flow()

    # --- pages --------------------------------------------------------------
    def _build_home_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        page.setObjectName("homePage")
        lay = QtWidgets.QVBoxLayout(page)
        lay.setContentsMargins(36, 32, 36, 26)
        lay.setSpacing(0)
        lay.addStretch(1)
        logo = QtWidgets.QLabel()
        logo.setPixmap(icons.raw_pixmap("logo", 96))
        logo.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(logo)
        title = widgets.label("AMD64 Linmac26", "heroTitle")
        title.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(title)
        sub = widgets.label(
            edition.tr("在普通 Linux 桌面窗口里原生运行 x86_64 macOS 26 用户态",
                       "Run the x86_64 macOS 26 userland natively in a Linux desktop window"),
            "heroSub", wrap=True)
        sub.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(sub)
        lay.addSpacing(22)

        card = widgets.Card()
        card.setMinimumWidth(420)
        card.setMaximumWidth(520)
        self.home_status = widgets.label("", "statusText", wrap=True)
        card.body.addWidget(self.home_status)
        lay.addWidget(card, 0, QtCore.Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(18)

        btns = widgets.hbox(spacing=12)
        self.start_btn = widgets.button(edition.tr("启动 macOS", "Start macOS"), "primary", "play", self.start_system)
        self.start_btn.setMinimumSize(156, 40)
        self.settings_btn = widgets.button(edition.tr("设置", "Settings"), None, "settings", lambda: self.open_settings(0))
        self.settings_btn.setMinimumHeight(40)
        self.guide_btn = widgets.button(edition.tr("首次设置向导", "Setup guide"), "ghost", "guide",
                                        lambda: self.show_setup_guide(0))
        self.guide_btn.setMinimumHeight(40)
        btns.addStretch(1)
        btns.addWidget(self.start_btn)
        btns.addWidget(self.settings_btn)
        btns.addWidget(self.guide_btn)
        btns.addStretch(1)
        lay.addLayout(btns)
        lay.addSpacing(16)
        foot = widgets.label(f"v{edition.VERSION} · {edition.LICENSE_ID}", "caption")
        foot.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(foot)
        lay.addStretch(2)
        self._set_home_status(edition.tr("系统已就绪 · 点“启动 macOS”进入桌面",
                                         "Ready · click Start macOS to enter the desktop"), "muted")
        return page

    def _build_screen_page(self) -> tuple[QtWidgets.QWidget, ScreenView, QtWidgets.QToolButton]:
        page = QtWidgets.QFrame()
        page.setObjectName("screenPage")
        lay = QtWidgets.QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        view = ScreenView(self.link)
        view.filesDropped.connect(self._on_files_dropped)
        lay.addWidget(view, 1)
        handle = QtWidgets.QToolButton()
        handle.setObjectName("screenHandle")
        handle.setIcon(icons.icon("settings"))
        handle.setIconSize(QtCore.QSize(18, 18))
        handle.setToolTip(edition.tr("控制菜单", "Control menu"))
        handle.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QtWidgets.QMenu(handle)
        menu.addAction(icons.icon("settings"), edition.tr("设置…", "Settings…"), lambda: self.open_settings(0))
        menu.addAction(icons.icon("restart"), edition.tr("重新启动 macOS", "Restart macOS"), self.restart_system)
        menu.addAction(icons.icon("stop"), edition.tr("关机并回到启动页", "Shut down to launcher"), self.shutdown_to_home)
        handle.setMenu(menu)
        handle.setVisible(self.config.top_handle)
        view.set_overlay(handle)
        return page, view, handle

    # --- state helpers ------------------------------------------------------
    def _set_home_status(self, text: str, tone: str = "muted") -> None:
        c = theme.tokens().get(tone if tone in ("accent", "danger", "success", "warn") else "accent", theme.tokens()["accent"])
        if tone == "muted":
            c = theme.tokens()["text_muted"]
        self.home_status.setText(f'<span style="color:{c}">●</span>&nbsp;&nbsp;{text}')

    def _apply_input_options(self) -> None:
        self.screen_view.swap_alt_cmd = self.config.swap_alt_cmd
        self.screen_view.natural_scroll = self.config.natural_scroll
        self.handle.setVisible(self.config.top_handle)

    def _apply_theme(self) -> None:
        app = QtWidgets.QApplication.instance()
        if app is not None:
            theme.apply_theme(app, self.config.theme)
            icons._icon_cache.clear()
            app.setWindowIcon(icons.app_icon())
            self.handle.setIcon(icons.icon("settings"))
            for w in QtWidgets.QApplication.allWidgets():
                name = w.property("iconName")
                if isinstance(w, QtWidgets.QAbstractButton) and isinstance(name, str) and name:
                    w.setIcon(icons.icon(name))
            self.screen_view.update()
            self.update()

    def _initial_flow(self) -> None:
        has_root = os.path.isfile(os.path.join(self.config.effective_root(), "sbin", "launchd"))
        if self.opts.guide_step >= 0:
            self.show_setup_guide(self.opts.guide_step)
        elif self.config.setup_done and has_root and not self.opts.no_start:
            QtCore.QTimer.singleShot(50, self.start_system)
        elif (self.opts.kernel_override or self.opts.stub_demo) and not self.opts.no_start:
            QtCore.QTimer.singleShot(50, self.start_system)
        elif self.opts.no_start and has_root:
            self.stack.setCurrentWidget(self.home_page)
            self._set_home_status(edition.tr("系统已就绪 · 点“启动 macOS”进入桌面",
                                             "Ready · click Start macOS to enter the desktop"), "accent")
        else:
            self.show_setup_guide(0)

    # --- system lifecycle ---------------------------------------------------
    def start_system(self) -> None:
        if self.engine.running:
            self.engine.stop()
        root_ok = os.path.isfile(os.path.join(self.config.effective_root(), "sbin", "launchd"))
        kernel = self.opts.kernel_override or find_helper("ikernel")
        is_stub = kernel.endswith("ikernel-stub")
        if not is_stub and not root_ok:
            self.show_setup_guide(4)
            return
        root = self.config.effective_root()
        allow_gpu = False
        if not is_stub:
            ok, note = system_components.ensure_app_components(
                root, self.config.installer_path(), find_helper("fwprep"))
            if note or not ok:
                self.statusBar().setVisible(True)
                self.statusBar().showMessage(note or edition.tr("应用组件补全失败", "App component fix-up failed"), 6000)
            code = self.config.guest_locale
            if code == "auto":
                code = "zh" if edition.is_chinese() else "en"
            ok_loc, err_loc = system_components.apply_guest_locale(root, code)
            if not ok_loc:
                self.statusBar().setVisible(True)
                self.statusBar().showMessage(
                    edition.tr("写入系统语言偏好失败（%s），继续使用系统默认语言",
                               "Cannot write the guest language preferences (%s)").replace("%s", err_loc), 6000)
            if self.config.gpu:
                allow_gpu = system_components.ensure_gpu_bundle(root)
                if not allow_gpu:
                    self.statusBar().setVisible(True)
                    self.statusBar().showMessage(
                        edition.tr("未找到 GPU 加速组件，使用软件显示路径",
                                   "GPU components not found; using the software display path"), 6000)
        self.screen_view.clear()
        self.screen_view.setPlaceholder(edition.tr("正在启动 macOS 26…\n首次启动可能需要一两分钟，请稍候。",
                                                   "Starting macOS 26…\nThe first start may take a minute or two."))
        self.stack.setCurrentWidget(self.screen_page)
        self._apply_input_options()
        self.framed_once = False
        if self.engine.start(self.config, kernel_override=self.opts.kernel_override,
                             stub_demo=self.opts.stub_demo, allow_gpu=allow_gpu):
            self.link.start(self.engine.port)
            self.screen_view.setFocus()
            self._set_home_status(edition.tr("正在启动 macOS 26…", "Starting macOS 26…"), "accent")
            if self.config.clipboard:
                self.clipboard_share.start(ClipboardShare.folder_in(root))
        else:
            self.stack.setCurrentWidget(self.home_page)

    def _stop_engine(self) -> None:
        self.clipboard_share.stop()
        self.link.stop()
        self.engine.stop()

    def restart_system(self) -> None:
        self._stop_engine()
        QtCore.QTimer.singleShot(60, self.start_system)

    def shutdown_to_home(self) -> None:
        self._stop_engine()
        self.screen_view.clear()
        self.stack.setCurrentWidget(self.home_page)
        self._set_home_status(edition.tr("已关机 · 随时可以启动", "Shut down · ready to start"), "muted")

    def show_setup_guide(self, step: int = 0) -> None:
        self.stack.setCurrentWidget(self.guide_page)
        self.guide_page.start_flow(step)
        self._apply_input_options()

    # --- engine / link signals ----------------------------------------------
    def _on_engine_failed(self, message: str) -> None:
        self.statusBar().setVisible(True)
        self.statusBar().showMessage(message, 8000)
        self._set_home_status(message, "danger")
        if self.stack.currentWidget() is self.screen_page:
            self.stack.setCurrentWidget(self.home_page)

    def _on_frame(self, image: QtGui.QImage, _seq: int) -> None:
        if not self.framed_once:
            self.framed_once = True
            self._adapt_window_to_frame(image.size())
        self.screen_view.setFrame(image)

    def _adapt_window_to_frame(self, frame_size: QtCore.QSize) -> None:
        fw, fh = frame_size.width(), frame_size.height()
        if fw <= 0 or fh <= 0:
            return
        screen = QtGui.QGuiApplication.primaryScreen()
        avail = screen.availableGeometry().size() if screen is not None else QtCore.QSize(1600, 1000)
        maxw = max(960, int(avail.width() * 0.92))
        maxh = max(600, int(avail.height() * 0.92) - 24)
        scale = min(1.25, maxw / fw, maxh / fh)
        self.resize(max(640, round(fw * scale)), max(420, round(fh * scale)))

    def _on_power(self, on: bool, _refresh: int) -> None:
        self.screen_view.setPower(on)

    def _on_link_connected(self, connected: bool) -> None:
        if connected:
            self.statusBar().setVisible(True)
            self.statusBar().showMessage(
                edition.tr("已连接到 macOS 屏幕链路", "Connected to the macOS panel link"), 4000)

    def _on_kernel_finished(self, code: int, signalled: bool) -> None:
        self.clipboard_share.stop()
        self.link.stop()
        self.screen_view.clear()
        self.stack.setCurrentWidget(self.home_page)
        if signalled:
            self._set_home_status(
                edition.tr("macOS 被信号 {n} 终止 · 可重新启动", "macOS was terminated by signal {n}").format(n=code),
                "danger")
        elif code == ord("H"):
            self._set_home_status(edition.tr("macOS 已关机 · 随时可以重新启动", "macOS shut down · ready to start"), "muted")
        elif code == ord("R"):
            self._set_home_status(edition.tr("macOS 正在重启", "macOS is restarting"), "accent")
            QtCore.QTimer.singleShot(150, self.start_system)
            return
        else:
            self._set_home_status(
                edition.tr("macOS 已停止（退出码 {n}）· 可重新启动", "macOS stopped (exit code {n}) · restartable").format(n=code),
                "muted")
        self.statusBar().setVisible(True)
        self.statusBar().showMessage(self.home_status.text(), 6000)

    # --- settings -----------------------------------------------------------
    def open_settings(self, page=0) -> None:
        if self.settings_dialog is not None:
            return
        idx = page if isinstance(page, int) else (PAGE_KEYS.index(page) if page in PAGE_KEYS else 0)
        callbacks = {
            "restart": self.restart_system,
            "shutdown": self.shutdown_to_home,
            "rerun_guide": lambda: self.show_setup_guide(0),
            "input_options": self._apply_input_options,
            "theme_changed": self._apply_theme,
        }
        dlg = SettingsDialog(self.config, self.engine.running, callbacks, idx, self)
        self.settings_dialog = dlg
        try:
            dlg.exec()
        finally:
            self.settings_dialog = None
        self._apply_input_options()
        if self.stack.currentWidget() is self.home_page:
            self._set_home_status(edition.tr("系统已就绪 · 点“启动 macOS”进入桌面",
                                             "Ready · click Start macOS to enter the desktop"), "muted")

    # --- dragged files ------------------------------------------------------
    def _status(self, text: str, ms: int = 6000) -> None:
        self.statusBar().setVisible(True)
        self.statusBar().showMessage(text, ms)

    def _on_files_dropped(self, paths: list) -> None:
        if not self.engine.running:
            self._status(edition.tr("请先启动 macOS 再拖入文件。", "Start macOS before dropping files."), 5000)
            return
        root = self.config.effective_root()
        desktop = os.path.join(root, "Users", "darwin", "Desktop")
        images: list[str] = []
        files: list[str] = []
        for p in paths:
            if not isinstance(p, str) or not p:
                continue
            if p.lower().endswith((".dmg", ".xip")) and os.path.isfile(p):
                images.append(p)
            else:
                files.append(p)
        for image in images:
            self._install_image(image, desktop)
        if files:
            if not os.path.isdir(desktop):
                self._status(edition.tr("系统中还没有桌面目录，稍后再试。", "The guest desktop folder is not ready yet."), 5000)
                return
            self._status(edition.tr("正在把 %s 个文件复制到 macOS 桌面…", "Copying %s file(s) to the macOS desktop…")
                         .replace("%s", str(len(files))), 5000)
            th = CopyToDesktopThread(files, desktop, self)
            th.done.connect(lambda failed: self._status(
                edition.tr("部分文件复制失败（%s 个）", "Some files could not be copied (%s)")
                .replace("%s", str(failed)) if failed else
                edition.tr("文件已放到 macOS 的桌面上。", "Files are on the macOS desktop."), 4500))
            th.start()
            self._copy_threads = getattr(self, "_copy_threads", []) + [th]

    def _install_image(self, image: str, desktop: str) -> None:
        fwprep = find_helper("fwprep")
        name = os.path.basename(image)
        if not fwprep:
            self._copy_to_desktop([image], desktop)
            return
        self._status(edition.tr("正在安装 %s…", "Installing %s…").replace("%s", name), 600000)
        th = ImageInstallThread(fwprep, self.config.effective_root(), image, self)
        th.message.connect(lambda text: self._status(text, 600000))
        th.done.connect(lambda: self._status(
            edition.tr("%s 已安装到 macOS 的应用程序中。", "%s was installed into macOS Applications.")
            .replace("%s", name), 6000))
        th.failed.connect(lambda err: self._install_failed(image, desktop, err))
        self._image_thread = th
        th.start()

    def _install_failed(self, image: str, desktop: str, err: str) -> None:
        self._status(edition.tr("镜像未能直接安装，已尝试放到桌面。", "The image could not be installed; copied to the desktop instead."), 5000)
        self._copy_to_desktop([image], desktop)

    def _copy_to_desktop(self, files: list[str], desktop: str) -> None:
        if not os.path.isdir(desktop):
            return
        th = CopyToDesktopThread(files, desktop, self)
        th.done.connect(lambda failed: self._status(
            edition.tr("文件已放到 macOS 的桌面上。", "Files are on the macOS desktop.") if not failed
            else edition.tr("部分文件复制失败（%s 个）", "Some files could not be copied (%s)").replace("%s", str(failed)), 4500))
        th.start()
        self._copy_threads = getattr(self, "_copy_threads", []) + [th]

    # --- window -------------------------------------------------------------
    def grab_current(self, path: str) -> bool:
        w = QtWidgets.QApplication.activeModalWidget() or self
        pm = w.grab()
        return bool(pm.save(path))

    def closeEvent(self, e) -> None:
        self._stop_engine()
        super().closeEvent(e)
