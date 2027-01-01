# SPDX-License-Identifier: GPL-3.0-or-later
"""Entry point for the PySide6 host, mirroring the C++ command-line contract."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys

from PySide6 import QtCore, QtWidgets

from . import edition, icons, network_check, theme
from .config import HostConfig
from .main_window import LaunchOptions, MainWindow

SETTINGS_PAGES = ["device", "display", "controls", "apps", "storage", "language", "hardware", "support", "about"]


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="amd64-linmac26", allow_abbrev=False,
        description="AMD64 Linmac26: iDroid-style launcher and host settings for macOS 26 on Linux.")
    p.add_argument("--libexec", metavar="DIR", help="Folder of ikernel, fwprep, apfelkern-session, ikernel-stub.")
    p.add_argument("--kernel", metavar="PATH", help="Override kernel binary (e.g. ikernel-stub for testing).")
    p.add_argument("--root", metavar="DIR", help="Override guest root directory for this run.")
    p.add_argument("--panel", metavar="WxH", help="Guest screen size WxH for this run.")
    p.add_argument("--port", type=int, metavar="PORT", help="Panel TCP port for this run.")
    p.add_argument("--stub-demo", action="store_true", help="Run with ikernel-stub even without an installed system.")
    p.add_argument("--no-start", action="store_true", help="Do not start the kernel automatically.")
    p.add_argument("--open-settings", action="store_true", help="Open the settings dialog after startup.")
    p.add_argument("--settings-page", default="device", metavar="PAGE",
                   help="Settings page to open (device, display, controls, apps, storage, language, hardware, support, about).")
    p.add_argument("--guide-step", type=int, default=-1, metavar="N", help="Open a specific setup guide step (0-5).")
    p.add_argument("--grab", metavar="FILE", help="Test: save a screenshot of the window to this file and quit.")
    p.add_argument("--grab-delay", type=int, default=1200, metavar="MS",
                   help="Test: delay after startup before saving --grab, ms.")
    p.add_argument("--shot", action="append", default=[], metavar="FILE@SEC",
                   help="Test: save screenshot to file after N seconds (repeatable: file@sec).")
    p.add_argument("--quit-after", type=int, metavar="SEC", help="Test: cleanly close the window after N seconds.")
    p.add_argument("--edition-info", action="store_true", help="Print edition isolation parameters as JSON and exit.")
    p.add_argument("--network-check", action="store_true",
                   help="Print a network diagnostic report (interfaces, DNS, HTTPS) and exit.")
    return p


def _edition_info() -> str:
    o = {
        "productName": edition.PRODUCT_NAME,
        "packageName": edition.PACKAGE_NAME,
        "fullEdition": False,
        "desktopId": edition.DESKTOP_ID,
        "iconName": edition.ICON_NAME,
        "defaultPort": edition.DEFAULT_PORT,
        "configPath": edition.config_path(),
        "dataDir": edition.data_dir(),
        "version": edition.VERSION,
    }
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def _find_stub() -> str:
    from .engine import find_helper
    return find_helper("ikernel-stub")


def _split_shot(spec: str) -> tuple[str, int]:
    if "@" in spec:
        path, _, secs = spec.rpartition("@")
        try:
            return path, int(secs)
        except ValueError:
            return path, 10
    return spec, 10


def main(argv: list[str] | None = None) -> int:
    opts = _parser().parse_args(argv)
    edition.migrate_legacy_dirs()
    if opts.libexec:
        os.environ["AMD64_LINMAC26_LIBEXEC"] = opts.libexec
    if opts.edition_info:
        print(_edition_info())
        return 0
    if opts.network_check:
        try:
            edition.set_ui_lang(HostConfig.load().resolved_lang())
        except Exception:
            pass
        print(network_check.run_network_check())
        return 0

    app = QtWidgets.QApplication([sys.argv[0]])
    app.setOrganizationName("AMD64 Linmac26")
    app.setApplicationName(edition.PRODUCT_NAME)
    app.setApplicationVersion(edition.VERSION)
    try:
        app.setDesktopFileName(edition.DESKTOP_ID)
    except Exception:
        pass

    config = HostConfig.load()
    if opts.root:
        config.root = opts.root
    if opts.panel:
        config.panel = opts.panel
    if opts.port is not None:
        config.port = opts.port & 0xFFFF
    theme.apply_theme(app, config.theme)
    icons._icon_cache.clear()
    app.setWindowIcon(icons.app_icon())

    kernel_override = opts.kernel or ""
    if opts.stub_demo and not kernel_override:
        kernel_override = _find_stub()
        if not config.root:
            config.root = edition.default_guest_root()

    page_key = (opts.settings_page or "device").lower()
    page_idx = SETTINGS_PAGES.index(page_key) if page_key in SETTINGS_PAGES else 0
    lo = LaunchOptions(
        kernel_override=kernel_override, stub_demo=opts.stub_demo, no_start=opts.no_start,
        open_settings=opts.open_settings, settings_page=page_idx, guide_step=opts.guide_step,
        grab_file=opts.grab or "", grab_delay_ms=max(0, opts.grab_delay))
    window = MainWindow(config, lo)
    window.show()

    if opts.open_settings:
        QtCore.QTimer.singleShot(300, lambda: window.open_settings(page_idx))
    for spec in opts.shot:
        path, secs = _split_shot(spec)
        QtCore.QTimer.singleShot(max(100, secs * 1000), lambda p=path: window.grab().save(p))
    if opts.quit_after is not None:
        QtCore.QTimer.singleShot(max(1, opts.quit_after) * 1000, lambda: (window.close(), app.quit()))
    if opts.grab:
        def do_grab() -> None:
            window.grab_current(opts.grab)
            window.close()
            app.quit()
        QtCore.QTimer.singleShot(max(50, opts.grab_delay), do_grab)

    stop_flag = {"stop": False}

    def on_signal(*_args) -> None:
        stop_flag["stop"] = True
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        try:
            signal.signal(sig, on_signal)
        except (ValueError, OSError):
            pass
    sig_timer = QtCore.QTimer()
    sig_timer.setInterval(200)

    def poll_signal() -> None:
        if stop_flag["stop"]:
            window.close()
            app.quit()
    sig_timer.timeout.connect(poll_signal)
    sig_timer.start()
    return app.exec()
