# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings dialog: sidebar list + stacked pages, all Qt Widgets lay out by managers."""

from __future__ import annotations

import glob
import os
import platform
import shutil

from PySide6 import QtCore, QtGui, QtWidgets

from . import census, edition, icons, network_check, widgets
from .config import HostConfig
from .engine import find_helper

PAGE_KEYS = ["device", "display", "controls", "apps", "storage", "language", "hardware", "support", "about"]


class SettingsDialog(QtWidgets.QDialog):
    def __init__(self, config: HostConfig, running: bool, callbacks: dict,
                 initial_page: int = 0, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.running = running
        self.callbacks = callbacks
        self.setWindowTitle(edition.tr("设置", "Settings"))
        self.resize(920, 640)
        self.setMinimumSize(760, 520)

        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QtWidgets.QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(220)
        sl = QtWidgets.QVBoxLayout(side)
        sl.setContentsMargins(14, 20, 14, 14)
        sl.setSpacing(10)
        sl.addWidget(widgets.label(edition.tr("设置", "Settings"), "pageTitle"))
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText(edition.tr("搜索设置项", "Search settings"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_nav)
        sl.addWidget(self.search)
        self.nav = QtWidgets.QListWidget()
        self.nav.setIconSize(QtCore.QSize(18, 18))
        self.nav.setSpacing(2)
        self.nav.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        entries = [
            ("device", edition.tr("设备", "Device"), "device"),
            ("display", edition.tr("显示与图形", "Display and graphics"), "display"),
            ("controls", edition.tr("导航与输入", "Navigation and input"), "input"),
            ("apps", edition.tr("应用与文件", "Apps and files"), "apps"),
            ("storage", edition.tr("存储与数据", "Storage and data"), "storage"),
            ("language", edition.tr("语言", "Language"), "language"),
            ("hardware", edition.tr("硬件与权限", "Hardware and permissions"), "hardware"),
            ("support", edition.tr("反馈与诊断", "Feedback and diagnostics"), "support"),
            ("about", edition.tr("关于与更新", "About and updates"), "about"),
        ]
        self._nav_icons: list[tuple[QtWidgets.QListWidgetItem, str]] = []
        for key, text, icon_name in entries:
            item = QtWidgets.QListWidgetItem(icons.icon(icon_name), text)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, key)
            item.setSizeHint(QtCore.QSize(0, 38))
            self.nav.addItem(item)
            self._nav_icons.append((item, icon_name))
        sl.addWidget(self.nav, 1)
        sl.addWidget(widgets.label(f"AMD64 Linmac26 v{edition.VERSION}", "caption"))
        root.addWidget(side)

        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(self._page_device())
        self.stack.addWidget(self._page_display())
        self.stack.addWidget(self._page_controls())
        self.stack.addWidget(self._page_apps())
        self.stack.addWidget(self._page_storage())
        self.stack.addWidget(self._page_language())
        self.stack.addWidget(self._page_hardware())
        self.stack.addWidget(self._page_support())
        self.stack.addWidget(self._page_about())
        root.addWidget(self.stack, 1)

        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.set_page(initial_page)

    # --- helpers ------------------------------------------------------------
    def _call(self, name: str) -> None:
        cb = self.callbacks.get(name)
        if cb:
            cb()

    def _close_and(self, name: str) -> None:
        self.accept()
        QtCore.QTimer.singleShot(0, lambda: self._call(name))

    def _open_dir(self, path: str) -> None:
        if path and os.path.isdir(path):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))

    def _filter_nav(self, text: str) -> None:
        q = text.strip().lower()
        current = self.nav.currentRow()
        first_visible = -1
        for i in range(self.nav.count()):
            item = self.nav.item(i)
            key = str(item.data(QtCore.Qt.ItemDataRole.UserRole))
            match = not q or q in item.text().lower() or q in key
            item.setHidden(not match)
            if match and first_visible < 0:
                first_visible = i
        if first_visible >= 0 and self.nav.item(current) is not None and self.nav.item(current).isHidden():
            self.nav.setCurrentRow(first_visible)

    def _combo(self, items: list[tuple[str, object]], current=None) -> QtWidgets.QComboBox:
        cb = QtWidgets.QComboBox()
        for text, value in items:
            cb.addItem(text, value)
        if current is not None:
            idx = cb.findData(current)
            if idx >= 0:
                cb.setCurrentIndex(idx)
        cb.setMinimumWidth(180)
        return cb

    def _rows_card(self, title: str | None = None) -> widgets.Card:
        card = widgets.Card()
        if title:
            card.body.addWidget(widgets.label(title, "sectionTitle"))
        return card

    def set_page(self, key_or_index) -> None:
        if isinstance(key_or_index, int):
            idx = max(0, min(len(PAGE_KEYS) - 1, key_or_index))
        else:
            idx = PAGE_KEYS.index(key_or_index) if key_or_index in PAGE_KEYS else 0
        self.nav.setCurrentRow(idx)

    # --- pages --------------------------------------------------------------
    def _page_device(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(edition.tr("设备", "Device")))
        root = self.config.effective_root()
        prepared = os.path.isfile(os.path.join(root, "sbin", "launchd"))
        state = (edition.tr("正在运行", "Running") if self.running else
                 edition.tr("已安装，当前未运行", "Installed, not running") if prepared else
                 edition.tr("尚未安装", "Not installed"))
        card = self._rows_card(edition.tr("当前系统", "System"))
        card.body.addWidget(widgets.Row(edition.tr("状态", "Status"), widgets.badge(state, "ok" if self.running else "muted")))
        card.body.addWidget(widgets.Row(edition.tr("系统目录", "System folder"), widgets.label(root, "rowHint", wrap=True)))
        page.body.addWidget(card)

        power = self._rows_card(edition.tr("电源", "Power"))
        b_restart = widgets.button(edition.tr("重新启动 macOS", "Restart macOS"), icon_name="restart",
                                   handler=lambda: self._close_and("restart"))
        b_off = widgets.button(edition.tr("关机并回到启动页", "Shut down to launcher"), icon_name="stop",
                               handler=lambda: self._close_and("shutdown"))
        row = widgets.hbox(spacing=8)
        row.addWidget(b_restart)
        row.addWidget(b_off)
        row.addStretch(1)
        power.body.addLayout(row)
        page.body.addWidget(power)

        setup = self._rows_card(edition.tr("初始设置", "Setup"))
        setup.body.addWidget(widgets.Row(
            edition.tr("重新运行首次设置向导…", "Run first-run setup again…"),
            widgets.button(edition.tr("打开向导", "Open guide"), icon_name="guide", handler=self._rerun_guide),
            edition.tr("查看或重新执行欢迎、设备检查、固件与首次启动步骤（已安装的系统不会自动删除）。",
                       "Review the welcome, device check, firmware and first-boot steps; the installed system is kept.")))
        page.body.addWidget(setup)
        page.body.addStretch(1)
        return page

    def _page_display(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(
            edition.tr("显示与图形", "Display and graphics"),
            edition.tr("设置宿主窗口的起始分辨率、刷新率与图形加速。", "Starting resolution, refresh rate and graphics acceleration.")))
        appear = self._rows_card(edition.tr("外观", "Appearance"))
        theme = self._combo([
            (edition.tr("跟随系统", "Follow system"), "system"),
            (edition.tr("浅色", "Light"), "light"),
            (edition.tr("深色", "Dark"), "dark"),
        ], self.config.theme)

        def theme_changed(_i: int) -> None:
            self.config.theme = str(theme.currentData())
            self.config.save()
            self._call("theme_changed")
            for item, name in self._nav_icons:
                item.setIcon(icons.icon(name))
        theme.currentIndexChanged.connect(theme_changed)
        appear.body.addWidget(widgets.Row(edition.tr("主题模式", "Theme"), theme,
                                          edition.tr("AMD64 Linmac26 界面的外观，不影响 macOS 内部的外观设置。",
                                                     "Look of the AMD64 Linmac26 shell; macOS keeps its own appearance.")))
        page.body.addWidget(appear)

        disp = self._rows_card(edition.tr("分辨率与刷新率", "Resolution and refresh rate"))
        presets = ["1280x800", "1440x900", "1600x1000", "1680x1050", "1920x1200", "2560x1600"]
        if self.config.panel not in presets:
            presets.insert(0, self.config.panel)
        res = self._combo([(p, p) for p in presets], self.config.panel)
        res.setEditable(False)

        def res_changed(_i: int) -> None:
            self.config.panel = str(res.currentData())
            self.config.save()
        res.currentIndexChanged.connect(res_changed)
        custom_btn = widgets.button(edition.tr("自定义…", "Custom…"), handler=lambda: self._custom_resolution(res))
        row = widgets.hbox(spacing=8)
        row.addWidget(res)
        row.addWidget(custom_btn)
        disp.body.addWidget(widgets.Row(edition.tr("分辨率", "Resolution"), row,
                                        edition.tr("起始分辨率；macOS 启动后也可在“系统设置 → 显示器”中实时切换模式。",
                                                   "Starting resolution; macOS can also switch modes live in System Settings → Displays.")))
        refresh = self._combo([("30 Hz", 30), ("60 Hz", 60), ("120 Hz", 120)], self.config.refresh)

        def refresh_changed(_i: int) -> None:
            self.config.refresh = int(refresh.currentData())
            self.config.save()
        refresh.currentIndexChanged.connect(refresh_changed)
        disp.body.addWidget(widgets.Row(edition.tr("刷新率", "Refresh rate"), refresh,
                                        edition.tr("访客显示刷新率（30 / 60 / 120 Hz）；默认 120 Hz。",
                                                   "Guest display refresh rate (30 / 60 / 120 Hz); default 120 Hz.")))
        top = QtWidgets.QCheckBox()
        top.setChecked(self.config.top_handle)

        def top_toggled(on: bool) -> None:
            self.config.top_handle = on
            self.config.save()
        top.toggled.connect(top_toggled)
        disp.body.addWidget(widgets.Row(edition.tr("显示顶部快捷拉柄", "Top shortcut handle"), top,
                                        edition.tr("在 macOS 画面顶部中央显示可展开控制菜单的小拉柄。",
                                                   "Shows a small handle at the top centre of the macOS picture.")))
        gpu = QtWidgets.QCheckBox()
        gpu.setChecked(self.config.gpu)

        def gpu_toggled(on: bool) -> None:
            self.config.gpu = on
            self.config.save()
        gpu.toggled.connect(gpu_toggled)
        disp.body.addWidget(widgets.Row(edition.tr("GPU 加速（Metal 合成 / Liquid Glass）", "GPU acceleration"),
                                        gpu, edition.tr("通过 reims-vgpu + metal2vulkan 经 Vulkan 运行 Metal 合成；关闭后走软件绘制。",
                                                        "Runs the Metal compositor through reims-vgpu + metal2vulkan on Vulkan; off uses software drawing.")))
        disp.body.addWidget(widgets.separator())
        restart_btn = widgets.button(edition.tr("现在重启 macOS 以应用显示设置", "Restart macOS now to apply"),
                                     icon_name="restart", handler=lambda: self._close_and("restart"))
        disp.body.addWidget(widgets.Row(edition.tr("应用更改", "Apply changes"), restart_btn,
                                         edition.tr("立即重启内核，使分辨率、刷新率与 GPU 加速开关生效。",
                                                    "Restart the kernel now so resolution, refresh rate and GPU apply.")))
        page.body.addWidget(disp)
        page.body.addStretch(1)
        return page

    def _custom_resolution(self, combo: QtWidgets.QComboBox) -> None:
        text, ok = QtWidgets.QInputDialog.getText(
            self, edition.tr("自定义分辨率", "Custom resolution"),
            edition.tr("输入分辨率（宽x高，如 1680x1050）", "Enter WIDTHxHEIGHT, e.g. 1680x1050"),
            QtWidgets.QLineEdit.EchoMode.Normal, self.config.panel)
        if not ok:
            return
        text = text.strip().lower().replace("×", "x")
        try:
            w, h = (int(x) for x in text.split("x", 1))
        except ValueError:
            w = h = 0
        if not (320 <= w <= 8192 and 320 <= h <= 8192):
            QtWidgets.QMessageBox.warning(
                self, self.windowTitle(),
                edition.tr("分辨率格式不正确，请输入 320–8192 之间的宽x高，例如 1440x900。",
                           "Invalid resolution; enter WIDTHxHEIGHT between 320 and 8192, e.g. 1440x900."))
            return
        val = f"{w}x{h}"
        self.config.panel = val
        self.config.save()
        if combo.findData(val) < 0:
            combo.addItem(val, val)
        combo.setCurrentIndex(combo.findData(val))

    def _page_controls(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(edition.tr("导航与输入", "Navigation and input")))
        card = self._rows_card(edition.tr("键盘与指针", "Keyboard and pointer"))
        swap = QtWidgets.QCheckBox()
        swap.setChecked(self.config.swap_alt_cmd)

        def swap_toggled(on: bool) -> None:
            self.config.swap_alt_cmd = on
            self.config.save()
            self._call("input_options")
        swap.toggled.connect(swap_toggled)
        card.body.addWidget(widgets.Row(edition.tr("交换 Alt ↔ Cmd", "Swap Alt ↔ Cmd"), swap,
                                        edition.tr("适合 Windows/Linux 键盘：Alt 作为 Command，Meta/Win 作为 Option。",
                                                   "For Windows/Linux keyboards: Alt acts as Command, Meta/Win as Option.")))
        natural = QtWidgets.QCheckBox()
        natural.setChecked(self.config.natural_scroll)

        def natural_toggled(on: bool) -> None:
            self.config.natural_scroll = on
            self.config.save()
            self._call("input_options")
        natural.toggled.connect(natural_toggled)
        card.body.addWidget(widgets.Row(edition.tr("自然滚动", "Natural scrolling"), natural,
                                        edition.tr("滚动方向与触控板一致；关闭后与传统鼠标滚轮方向一致。",
                                                   "Scroll like a trackpad; turn off for traditional wheel direction.")))
        clip = QtWidgets.QCheckBox()
        clip.setChecked(self.config.clipboard)

        def clip_toggled(on: bool) -> None:
            self.config.clipboard = on
            self.config.save()
        clip.toggled.connect(clip_toggled)
        card.body.addWidget(widgets.Row(edition.tr("共享剪贴板", "Shared clipboard"), clip,
                                        edition.tr("在宿主与 macOS 之间同步文本剪贴板（下次启动 macOS 时生效）。",
                                                   "Synchronise text clipboard between host and macOS (next start).")))
        page.body.addWidget(card)
        page.body.addStretch(1)
        return page

    def _page_apps(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(edition.tr("应用与文件", "Apps and files")))
        card = self._rows_card(edition.tr("共享文件夹", "Shared folder"))
        edit = QtWidgets.QLineEdit(self.config.share)
        edit.setPlaceholderText(edition.tr("选择要共享给 macOS 的宿主文件夹", "Pick a host folder to share with macOS"))

        def save_share() -> None:
            self.config.share = edit.text().strip()
            self.config.save()
        edit.editingFinished.connect(save_share)
        browse_btn = widgets.button(edition.tr("选择…", "Browse…"), icon_name="folder")

        def pick_folder() -> None:
            d = QtWidgets.QFileDialog.getExistingDirectory(self, edition.tr("选择共享文件夹", "Choose shared folder"), edit.text())
            if d:
                edit.setText(d)
                save_share()
        browse_btn.clicked.connect(pick_folder)
        row = widgets.hbox(spacing=8)
        row.addWidget(edit, 1)
        row.addWidget(browse_btn)
        card.body.addWidget(widgets.Row(edition.tr("共享给 macOS 的文件夹", "Folder shared with macOS"), row,
                                        edition.tr("显示为 /Users/darwin/Desktop/Shared（下次启动 macOS 时生效）。",
                                                   "Shown as /Users/darwin/Desktop/Shared (next start).")))
        page.body.addWidget(card)
        page.body.addStretch(1)
        return page

    def _browse_share(self, edit: QtWidgets.QLineEdit) -> None:
        d = QtWidgets.QFileDialog.getExistingDirectory(self, edition.tr("选择共享文件夹", "Choose shared folder"), edit.text())
        if d:
            edit.setText(d)
            self.config.share = d
            self.config.save()

    def _page_storage(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(
            edition.tr("存储与数据", "Storage and data"),
            edition.tr("查看系统与系统包的位置，并释放占用空间。", "Locations of the system and installer, and reclaiming space.")))
        card = self._rows_card(edition.tr("位置", "Locations"))
        self._st_root_lbl = widgets.label(self.config.effective_root(), "rowHint", wrap=True)
        self._st_pkg_lbl = widgets.label("", "rowHint", wrap=True)
        card.body.addWidget(widgets.Row(edition.tr("系统目录", "System folder"), self._st_root_lbl))
        open_sys = widgets.button(edition.tr("打开", "Open"), "ghost", "open",
                                  tooltip=self.config.effective_root(),
                                  handler=lambda: self._open_dir(self.config.effective_root()))
        card.body.addWidget(open_sys, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
        page.body.addWidget(card)

        pkg_card = self._rows_card(edition.tr("系统包", "Installer package"))
        pkg_card.body.addWidget(self._st_pkg_lbl)
        del_pkg = widgets.button(edition.tr("删除已导入的系统包", "Delete imported installer"), "danger",
                                 "stop", handler=self._delete_package)
        pkg_card.body.addWidget(del_pkg, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
        page.body.addWidget(pkg_card)

        data_card = self._rows_card(edition.tr("应用数据", "Application data"))
        data_card.body.addWidget(widgets.Row(edition.tr("数据目录", "Data folder"),
                                             widgets.label(edition.data_dir(), "rowHint", wrap=True)))
        open_data = widgets.button(edition.tr("打开数据目录", "Open data folder"), "ghost", "folder",
                                   handler=lambda: self._open_dir(edition.data_dir()))
        data_card.body.addWidget(open_data, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
        page.body.addWidget(data_card)

        danger = self._rows_card(edition.tr("释放空间", "Free space"))
        del_root = widgets.button(edition.tr("删除已准备的 macOS 系统", "Delete prepared macOS system"), "danger",
                                  handler=self._delete_root)
        danger.body.addWidget(widgets.Row(
            edition.tr("移除解包后的 macOS 系统", "Remove the unpacked macOS system"), del_root,
            edition.tr("会删除系统目录及其中的所有文件，不会删除系统包；下次启动需要重新准备。",
                       "Deletes the system folder and its contents, keeping the installer; preparation runs again next time.")))
        page.body.addWidget(danger)
        page.body.addStretch(1)
        self._refresh_storage()
        return page

    def _refresh_storage(self) -> None:
        root = self.config.effective_root()
        self._st_root_lbl.setText(root + ("" if os.path.isdir(root) else edition.tr("（尚未准备）", " (not prepared)")))
        pkg = self.config.installer_path()
        if os.path.isfile(pkg):
            from .setup_guide import _human_bytes
            self._st_pkg_lbl.setText(f"{pkg}\n{_human_bytes(os.path.getsize(pkg))}")
        else:
            self._st_pkg_lbl.setText(pkg + edition.tr("\n（未找到系统包）", "\n(not found)"))

    def _delete_package(self) -> None:
        pkg = self.config.installer_path()
        if not os.path.isfile(pkg):
            return
        ret = QtWidgets.QMessageBox.question(
            self, self.windowTitle(), edition.tr("确定删除已导入的系统包吗？", "Delete the imported installer package?"))
        if ret != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            os.remove(pkg)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), str(e))
        self._refresh_storage()

    def _delete_root(self) -> None:
        root = self.config.effective_root()
        if not os.path.isdir(root):
            return
        ret = QtWidgets.QMessageBox.question(
            self, self.windowTitle(),
            edition.tr("确定删除已准备的 macOS 系统吗？\n%s" % root, "Delete the prepared macOS system?\n%s" % root))
        if ret != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            shutil.rmtree(root)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), str(e))
        self._refresh_storage()

    def _page_language(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(edition.tr("语言", "Language")))
        card = self._rows_card(edition.tr("语言偏好", "Language preferences"))
        ui = self._combo([
            (edition.tr("跟随系统", "Follow system"), "auto"),
            ("中文", "zh"), ("English", "en"),
        ], self.config.lang)

        def ui_changed(_i: int) -> None:
            self.config.lang = str(ui.currentData())
            self.config.save()
        ui.currentIndexChanged.connect(ui_changed)
        card.body.addWidget(widgets.Row(edition.tr("AMD64 Linmac26 界面语言", "AMD64 Linmac26 interface language"), ui,
                                        edition.tr("界面语言的更改在重新打开应用后完整生效。",
                                                   "Interface language changes take full effect after reopening the app.")))
        guest = self._combo([
            (edition.tr("跟随界面", "Follow interface"), "auto"),
            (edition.tr("简体中文", "Simplified Chinese"), "zh"),
            ("English", "en"),
        ], self.config.guest_locale)

        def guest_changed(_i: int) -> None:
            self.config.guest_locale = str(guest.currentData())
            self.config.save()
        guest.currentIndexChanged.connect(guest_changed)
        card.body.addWidget(widgets.Row(edition.tr("macOS 系统语言", "macOS system language"), guest,
                                        edition.tr("在启动 macOS 前写入系统语言偏好（下次启动生效）。",
                                                   "Written into the guest before boot (next start).")))
        page.body.addWidget(card)
        page.body.addStretch(1)
        return page

    def _page_hardware(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(edition.tr("硬件与权限", "Hardware and permissions")))
        card = self._rows_card(edition.tr("本机环境", "This machine"))
        icds = glob.glob("/usr/share/vulkan/icd.d/*.json") + glob.glob("/etc/vulkan/icd.d/*.json")
        rows = [
            (edition.tr("处理器", "Processor"), platform.processor() or platform.machine()),
            (edition.tr("系统", "System"), f"{platform.system()} {platform.release()}"),
            (edition.tr("Vulkan 驱动", "Vulkan drivers"), ", ".join(os.path.basename(p) for p in icds[:4]) or "—"),
            (edition.tr("内核 ikernel", "ikernel"), find_helper("ikernel") or "—"),
            (edition.tr("GPU 进程 gpu-host", "gpu-host"), find_helper("gpu-host") or "—"),
            (edition.tr("固件工具 fwprep", "fwprep"), find_helper("fwprep") or "—"),
        ]
        for title, value in rows:
            card.body.addWidget(widgets.Row(title, widgets.label(value, "rowHint", wrap=True)))
        page.body.addWidget(card)
        page.body.addWidget(widgets.label(
            edition.tr("AMD64 Linmac26 在本地运行，不收集遥测；无需管理员权限即可使用。",
                       "AMD64 Linmac26 runs locally and collects no telemetry; no administrator rights are required."),
            "caption", wrap=True))
        page.body.addStretch(1)
        return page

    def _page_support(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(
            edition.tr("反馈与诊断", "Feedback and diagnostics"),
            edition.tr("查看日志位置并运行网络连通性诊断。", "Log locations and a network connectivity check.")))
        logs = os.path.join(edition.data_dir(), "logs")
        card = self._rows_card(edition.tr("日志", "Logs"))
        card.body.addWidget(widgets.Row(edition.tr("日志目录", "Log folder"), widgets.label(logs, "rowHint", wrap=True)))
        open_logs = widgets.button(edition.tr("打开日志目录", "Open log folder"), "ghost", "folder",
                                   handler=lambda: self._open_dir(logs))
        card.body.addWidget(open_logs, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
        page.body.addWidget(card)

        net = self._rows_card(edition.tr("网络诊断", "Network check"))
        self.net_out = QtWidgets.QPlainTextEdit()
        self.net_out.setReadOnly(True)
        self.net_out.setMinimumHeight(110)
        self.net_out.setPlaceholderText(edition.tr("点击“运行网络诊断”查看接口、DNS 与 HTTPS 状态。",
                                                   "Click \"Run network check\" to inspect interfaces, DNS and HTTPS."))
        net.body.addWidget(self.net_out)
        row = widgets.hbox(spacing=8)
        run_btn = widgets.button(edition.tr("运行网络诊断", "Run network check"), "primary", "network",
                                 handler=self._run_network)
        copy_btn = widgets.button(edition.tr("复制结果", "Copy result"), "ghost", "copy",
                                  handler=lambda: QtWidgets.QApplication.clipboard().setText(self.net_out.toPlainText()))
        row.addWidget(run_btn)
        row.addWidget(copy_btn)
        row.addStretch(1)
        net.body.addLayout(row)
        page.body.addWidget(net)

        boundary = self._rows_card(edition.tr("仿真边界（C2 账本 Top-8）", "Simulation boundary (C2 census Top-8)"))
        self.census_out = QtWidgets.QPlainTextEdit()
        self.census_out.setReadOnly(True)
        self.census_out.setMinimumHeight(130)
        self.census_out.setPlaceholderText(edition.tr(
            "启动 macOS 后，内核在退出或周期性写入缺失与宽容命中汇总。",
            "Start macOS; the kernel writes the missing/tolerant summary on exit and periodically."))
        boundary.body.addWidget(self.census_out)
        crow = widgets.hbox(spacing=8)
        refresh_census = widgets.button(edition.tr("刷新仿真边界", "Refresh census"), "ghost", "restart",
                                        handler=self._load_census)
        crow.addWidget(refresh_census)
        crow.addStretch(1)
        boundary.body.addLayout(crow)
        page.body.addWidget(boundary)
        self._load_census()
        page.body.addStretch(1)
        return page

    def _load_census(self) -> None:
        log_path = os.path.join(edition.data_dir(), "logs", "kernel-boot.log")
        data = census.latest_census(log_path)
        if data is None:
            self.census_out.setPlainText(edition.tr(
                "暂无内核汇总：启动 macOS 后，内核会在退出或周期性写入。",
                "No kernel census yet: it is written on exit or periodically while macOS runs."))
        else:
            self.census_out.setPlainText(census.format_summary(data))


    def _run_network(self) -> None:
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            text = network_check.run_network_check()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.net_out.setPlainText(text)

    def _page_about(self) -> QtWidgets.QWidget:
        page = widgets.ScrollPage()
        page.body.addWidget(widgets.page_header(edition.tr("关于与更新", "About and updates")))
        card = widgets.Card()
        head = widgets.hbox(spacing=14)
        logo = QtWidgets.QLabel()
        logo.setPixmap(icons.raw_pixmap("logo", 64))
        head.addWidget(logo, 0, QtCore.Qt.AlignmentFlag.AlignTop)
        texts = QtWidgets.QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(widgets.label("AMD64 Linmac26", "pageTitle"))
        texts.addWidget(widgets.label(
            edition.tr("版本 v{v} · {lic}", "Version v{v} · {lic}").format(v=edition.VERSION, lic=edition.LICENSE_ID),
            "muted"))
        texts.addWidget(widgets.label(edition.tr("在普通 Linux 桌面窗口里原生运行 x86_64 macOS 26 用户态。",
                                                 "Run the x86_64 macOS 26 userland natively in a Linux desktop window."), "rowLabel", wrap=True))
        head.addLayout(texts, 1)
        card.body.addLayout(head)
        card.body.addWidget(widgets.separator())
        card.body.addWidget(widgets.label(edition.tr(
            "本项目以 GPL-3.0-or-later 发布；macOS、Safari 等商标归 Apple Inc. 所有，本项目与 Apple 无关联，"
            "不包含也不分发任何 Apple 固件或系统镜像。",
            "Released under GPL-3.0-or-later; macOS and Safari are Apple trademarks; this project is not affiliated with "
            "Apple and contains no Apple firmware or system images."), "caption", wrap=True))
        card.body.addWidget(widgets.label(edition.REPO_URL, "rowHint"))
        page.body.addWidget(card)
        page.body.addStretch(1)
        return page

    def _rerun_guide(self) -> None:
        self.accept()
        self._call("rerun_guide")
