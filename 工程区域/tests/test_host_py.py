#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python unit tests for the host modules that need no Qt (Issue #21).

Run from the repository root:
    python3 -B -m unittest discover -s 工程区域/tests -p 'test_*.py' -v
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

APF = Path(__file__).resolve().parents[1] / "engine" / "apfelkern"
if str(APF) not in sys.path:
    sys.path.insert(0, str(APF))

from amd64_linmac26_py import census, edition  # noqa: E402
from amd64_linmac26_py.config import HostConfig  # noqa: E402

ENV_KEYS = ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "LANG", "LC_ALL", "LC_MESSAGES")


class HostTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._env = {k: os.environ.get(k) for k in ENV_KEYS}
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        os.environ["HOME"] = str(self.home)
        for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "LC_ALL", "LC_MESSAGES"):
            os.environ.pop(key, None)
        os.environ["LANG"] = "en_US.UTF-8"
        edition.set_ui_lang("zh")

    def tearDown(self) -> None:
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        edition.set_ui_lang("zh")
        self._tmp.cleanup()


class EditionTest(HostTestCase):
    def test_identity_and_default_paths(self) -> None:
        self.assertEqual(edition.PRODUCT_NAME, "AMD64 Linmac26")
        self.assertEqual(edition.PACKAGE_NAME, "amd64-linmac26")
        self.assertEqual(edition.DESKTOP_ID, "org.amd64linmac26.App")
        self.assertEqual(edition.ICON_NAME, "amd64-linmac26")
        self.assertEqual(edition.CONFIG_DIR, "amd64-linmac26")
        self.assertEqual(edition.DATA_FOLDER, "amd64-linmac26")
        self.assertEqual(edition.CONFIG_FILE, "standard.conf")
        self.assertEqual(edition.DEFAULT_PORT, 27042)
        self.assertEqual(edition.config_path(),
                         str(self.home / ".config" / "amd64-linmac26" / "standard.conf"))
        self.assertEqual(edition.data_dir(), str(self.home / ".local" / "share" / "amd64-linmac26"))
        self.assertEqual(edition.default_guest_root(),
                         str(self.home / ".local" / "share" / "amd64-linmac26" / "system" / "root"))
        self.assertEqual(edition.default_firmware_dir(),
                         str(self.home / ".local" / "share" / "amd64-linmac26" / "firmware"))

    def test_xdg_overrides(self) -> None:
        cfg, data = self.home / "cfg", self.home / "data"
        os.environ["XDG_CONFIG_HOME"] = str(cfg)
        os.environ["XDG_DATA_HOME"] = str(data)
        self.assertEqual(edition.config_path(), str(cfg / "amd64-linmac26" / "standard.conf"))
        self.assertEqual(edition.data_dir(), str(data / "amd64-linmac26"))

    def test_tr_and_language_resolution(self) -> None:
        os.environ["LANG"] = "zh_CN.UTF-8"
        self.assertEqual(edition.resolve_lang("auto"), "zh")
        os.environ["LANG"] = "en_US.UTF-8"
        self.assertEqual(edition.resolve_lang("auto"), "en")
        self.assertEqual(edition.resolve_lang("zh"), "zh")
        self.assertEqual(edition.resolve_lang("en"), "en")

        edition.set_ui_lang("en")
        self.assertFalse(edition.is_chinese())
        self.assertEqual(edition.tr("中文", "English"), "English")
        edition.set_ui_lang("zh")
        self.assertTrue(edition.is_chinese())
        self.assertEqual(edition.tr("中文", "English"), "中文")
        self.assertEqual(edition.tr("仅中文"), "仅中文")

    def test_migrate_legacy_dirs(self) -> None:
        old_data = self.home / ".local" / "share" / "ilinuxamd" / "system"
        old_cfg = self.home / ".config" / "ilinuxamd"
        old_data.mkdir(parents=True)
        (old_data / "marker").write_text("root", encoding="utf-8")
        old_cfg.mkdir(parents=True)
        (old_cfg / "standard.conf").write_text("[ui]\n", encoding="utf-8")

        edition.migrate_legacy_dirs()

        new_data = self.home / ".local" / "share" / "amd64-linmac26" / "system"
        new_cfg = self.home / ".config" / "amd64-linmac26"
        self.assertFalse((self.home / ".local" / "share" / "ilinuxamd").exists())
        self.assertFalse(old_cfg.exists())
        self.assertEqual((new_data / "marker").read_text(encoding="utf-8"), "root")
        self.assertEqual((new_cfg / "standard.conf").read_text(encoding="utf-8"), "[ui]\n")

        # A new folder that already exists is never overwritten: a later old folder stays put.
        old_cfg.mkdir(parents=True)
        (old_cfg / "other").write_text("keep", encoding="utf-8")
        edition.migrate_legacy_dirs()
        self.assertEqual((old_cfg / "other").read_text(encoding="utf-8"), "keep")
        self.assertFalse((new_cfg / "other").exists())

    def test_migrate_legacy_dirs_honors_xdg(self) -> None:
        data, cfg = self.home / "data", self.home / "cfg"
        os.environ["XDG_DATA_HOME"] = str(data)
        os.environ["XDG_CONFIG_HOME"] = str(cfg)
        (data / "ilinuxamd" / "logs").mkdir(parents=True)
        (cfg / "ilinuxamd").mkdir(parents=True)
        (cfg / "ilinuxamd" / "standard.conf").write_text("[x]\n", encoding="utf-8")

        edition.migrate_legacy_dirs()

        self.assertTrue((data / "amd64-linmac26" / "logs").is_dir())
        self.assertTrue((cfg / "amd64-linmac26" / "standard.conf").is_file())
        self.assertFalse((data / "ilinuxamd").exists())
        self.assertFalse((cfg / "ilinuxamd").exists())


class ConfigTest(HostTestCase):
    def test_load_defaults_without_file(self) -> None:
        cfg = HostConfig.load()
        self.assertFalse(cfg.setup_done)
        self.assertEqual(cfg.root, "")
        self.assertEqual(cfg.firmware_folder, "")
        self.assertEqual(cfg.panel, "1440x900")
        self.assertEqual(cfg.refresh, 120)
        self.assertEqual(cfg.port, 0)
        self.assertTrue(cfg.clipboard)
        self.assertTrue(cfg.gpu)
        self.assertEqual(cfg.share, "")
        self.assertFalse(cfg.swap_alt_cmd)
        self.assertTrue(cfg.natural_scroll)
        self.assertTrue(cfg.top_handle)
        self.assertEqual(cfg.theme, "dark")
        self.assertEqual(cfg.lang, "auto")
        self.assertEqual(cfg.guest_locale, "auto")
        self.assertEqual(cfg.download_connections, 6)
        self.assertEqual(cfg.log_cats, [])
        self.assertEqual(cfg.effective_port(), edition.DEFAULT_PORT)
        self.assertTrue(cfg.effective_root().endswith("amd64-linmac26/system/root"))
        self.assertTrue(cfg.installer_path().endswith("amd64-linmac26/firmware/InstallAssistant.pkg"))

    def test_save_load_roundtrip(self) -> None:
        cfg = HostConfig(
            setup_done=True, root="/r", firmware_folder="/fw", panel="1920x1200", refresh=60,
            port=12345, clipboard=False, gpu=False, share="/share", swap_alt_cmd=True,
            natural_scroll=False, top_handle=False, theme="light", lang="zh",
            guest_locale="en", download_connections=16, log_cats=["kMissing", "io"])
        cfg.save()
        self.assertTrue(Path(edition.config_path()).is_file())
        loaded = HostConfig.load()
        self.assertEqual(loaded, cfg)
        self.assertEqual(loaded.resolved_lang(), "zh")
        self.assertEqual(loaded.effective_root(), "/r")
        self.assertEqual(loaded.effective_firmware_folder(), "/fw")
        self.assertEqual(loaded.effective_port(), 12345)

    def test_load_clamps_invalid_values(self) -> None:
        path = Path(edition.config_path())
        path.parent.mkdir(parents=True)
        path.write_text(
            "[setup]\ndone = yes\n"
            "[system]\nguestLocale = fr\n"
            "[display]\npanel =\nrefresh = abc\nport = 70000\ntopHandle = off\ngpuAcceleration = 0\n"
            "[input]\nclipboard = no\nswapAltCmd = on\nnaturalScroll = false\n"
            "[files]\nshare = /tmp/s\n"
            "[ui]\ntheme = NEON\nlang = fr\n"
            "[firmware]\nconnections = 99\n"
            "[advanced]\nlogCats = @Invalid()\n",
            encoding="utf-8")
        cfg = HostConfig.load()
        self.assertTrue(cfg.setup_done)
        self.assertEqual(cfg.guest_locale, "auto")
        self.assertEqual(cfg.panel, "1440x900")
        self.assertEqual(cfg.refresh, 120)
        self.assertEqual(cfg.port, 70000 & 0xFFFF)
        self.assertFalse(cfg.top_handle)
        self.assertFalse(cfg.gpu)
        self.assertFalse(cfg.clipboard)
        self.assertTrue(cfg.swap_alt_cmd)
        self.assertFalse(cfg.natural_scroll)
        self.assertEqual(cfg.share, "/tmp/s")
        self.assertEqual(cfg.theme, "dark")
        self.assertEqual(cfg.lang, "auto")
        self.assertEqual(cfg.download_connections, 6)
        self.assertEqual(cfg.log_cats, [])

    def test_load_accepts_valid_optional_values(self) -> None:
        path = Path(edition.config_path())
        path.parent.mkdir(parents=True)
        path.write_text(
            "[system]\nguestLocale = zh\n"
            "[display]\nrefresh = 60\nport = 1234\n"
            "[ui]\ntheme = system\nlang = en\n"
            "[firmware]\nconnections = 1\n"
            "[advanced]\nlogCats = foo, bar\n",
            encoding="utf-8")
        cfg = HostConfig.load()
        self.assertEqual(cfg.guest_locale, "zh")
        self.assertEqual(cfg.refresh, 60)
        self.assertEqual(cfg.port, 1234)
        self.assertEqual(cfg.theme, "system")
        self.assertEqual(cfg.lang, "en")
        self.assertEqual(cfg.download_connections, 1)
        self.assertEqual(cfg.log_cats, ["foo", "bar"])
        self.assertEqual(cfg.resolved_lang(), "en")


class CensusTest(unittest.TestCase):
    def test_parse_and_latest(self) -> None:
        line = ('ikernel-census: {"version":1,"missing":[{"category":"bsd","name":"ioctl %#llx",'
                '"position":"bsd.cpp:1784","count":3}],"tolerant":[{"category":"bsd_fs","name":"mount",'
                '"position":"bsd_fs.cpp:1630","count":2}]}')
        data = census.parse_line(line)
        self.assertIsNotNone(data)
        self.assertEqual(data["missing"][0]["count"], 3)
        self.assertIsNone(census.parse_line("not a census line"))
        self.assertIsNone(census.parse_line("ikernel-census: {bad json"))
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "kernel-boot.log"
            log.write_text("boot line\n" + line + "\nnoise\n" + line.replace('"count":3', '"count":9') + "\n",
                           encoding="utf-8")
            latest = census.latest_census(str(log))
            self.assertIsNotNone(latest)
            self.assertEqual(latest["missing"][0]["count"], 9)
            self.assertIsNone(census.latest_census(str(Path(td) / "missing.log")))

    def test_format_top_n(self) -> None:
        data = {"missing": [{"category": "mig", "name": "task_info flavor %d", "position": "mig.cpp:549", "count": 2},
                            {"category": "iokit", "name": "ioctl", "position": "iokit.cpp:10", "count": 7}],
                "tolerant": []}
        self.assertEqual([r["count"] for r in census.top_entries(data, "missing", 1)], [7])
        text = census.format_summary(data, limit=8)
        self.assertIn("kMissing 未实现/降级 Top-8:", text)
        self.assertIn("[iokit] ioctl  (iokit.cpp:10)", text)
        self.assertIn("宽容命中（成功+零填充）: 暂无命中", text)
        self.assertIn("暂无命中", census.format_summary({}, limit=5))


if __name__ == "__main__":
    unittest.main()
