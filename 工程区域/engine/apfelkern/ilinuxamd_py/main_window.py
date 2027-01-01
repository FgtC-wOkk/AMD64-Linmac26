# SPDX-License-Identifier: GPL-3.0-or-later
"""Main window: launcher home page, setup guide page and the guest screen page."""

from __future__ import annotations

import os
from dataclasses import dataclass

from PySide6 import QtCore, QtGui, QtWidgets

from . import edition, icons, theme, widgets
from .config import HostConfig
from .engine import HostEngine, find_helper
from .panel_link import PanelLink, ScreenView
from .settings_dialog import PAGE_KEYS, SettingsDialog
from .setup_guide import SetupGuide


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
        title = widgets.label("iLinuxAMD", "heroTitle")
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
        self.screen_view.clear()
        self.screen_view.setPlaceholder(edition.tr("正在启动 macOS 26…\n首次启动可能需要一两分钟，请稍候。",
                                                   "Starting macOS 26…\nThe first start may take a minute or two."))
        self.stack.setCurrentWidget(self.screen_page)
        self._apply_input_options()
        self.framed_once = False
        if self.engine.start(self.config, kernel_override=self.opts.kernel_override, stub_demo=self.opts.stub_demo):
            self.link.start(self.engine.port)
            self.screen_view.setFocus()
            self._set_home_status(edition.tr("正在启动 macOS 26…", "Starting macOS 26…"), "accent")
        else:
            self.stack.setCurrentWidget(self.home_page)

    def _stop_engine(self) -> None:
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

    # --- window -------------------------------------------------------------
    def grab_current(self, path: str) -> bool:
        w = QtWidgets.QApplication.activeModalWidget() or self
        pm = w.grab()
        return bool(pm.save(path))

    def closeEvent(self, e) -> None:
        self._stop_engine()
        super().closeEvent(e)
