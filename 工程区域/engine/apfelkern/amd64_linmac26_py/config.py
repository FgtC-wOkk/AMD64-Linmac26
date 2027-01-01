# SPDX-License-Identifier: GPL-3.0-or-later
"""Host settings stored in ~/.config/amd64-linmac26/standard.conf (INI).

The file name and section/key layout are kept identical to the C++ host so an
existing installation keeps its settings when the PySide6 host replaces it.
"""

from __future__ import annotations

import configparser
import os
from dataclasses import dataclass, field

from . import edition


def _as_bool(section: configparser.SectionProxy, key: str, default: bool) -> bool:
    raw = section.get(key)
    if raw is None:
        return default
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


@dataclass
class HostConfig:
    setup_done: bool = False
    root: str = ""
    firmware_folder: str = ""
    panel: str = "1440x900"
    refresh: int = 120
    port: int = 0
    clipboard: bool = True
    gpu: bool = True
    share: str = ""
    swap_alt_cmd: bool = False
    natural_scroll: bool = True
    top_handle: bool = True
    theme: str = "dark"
    lang: str = "auto"
    guest_locale: str = "auto"
    download_connections: int = 6
    log_cats: list[str] = field(default_factory=list)

    @staticmethod
    def load() -> "HostConfig":
        c = HostConfig()
        path = edition.config_path()
        if not os.path.isfile(path):
            edition.set_ui_lang(edition.resolve_lang(c.lang))
            return c
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(path, encoding="utf-8")
        except (configparser.Error, OSError):
            edition.set_ui_lang(edition.resolve_lang(c.lang))
            return c

        def sec(name: str) -> configparser.SectionProxy:
            return parser[name] if parser.has_section(name) else parser["DEFAULT"]

        s = sec("setup")
        c.setup_done = _as_bool(s, "done", c.setup_done)
        s = sec("system")
        c.root = s.get("root", c.root).strip()
        c.firmware_folder = s.get("firmwareFolder", c.firmware_folder).strip()
        c.guest_locale = s.get("guestLocale", c.guest_locale).strip() or "auto"
        if c.guest_locale not in ("auto", "zh", "en"):
            c.guest_locale = "auto"
        s = sec("display")
        c.panel = s.get("panel", c.panel).strip() or c.panel
        try:
            c.refresh = int(s.get("refresh", c.refresh))
        except ValueError:
            c.refresh = 120
        try:
            c.port = int(s.get("port", c.port)) & 0xFFFF
        except ValueError:
            c.port = 0
        c.top_handle = _as_bool(s, "topHandle", c.top_handle)
        c.gpu = _as_bool(s, "gpuAcceleration", c.gpu)
        s = sec("input")
        c.clipboard = _as_bool(s, "clipboard", c.clipboard)
        c.swap_alt_cmd = _as_bool(s, "swapAltCmd", c.swap_alt_cmd)
        c.natural_scroll = _as_bool(s, "naturalScroll", c.natural_scroll)
        c.share = sec("files").get("share", c.share).strip()
        s = sec("ui")
        c.theme = (s.get("theme", c.theme).strip() or "dark").lower()
        if c.theme not in ("dark", "light", "system"):
            c.theme = "dark"
        c.lang = (s.get("lang", c.lang).strip() or "auto").lower()
        if c.lang not in ("auto", "zh", "en"):
            c.lang = "auto"
        try:
            c.download_connections = int(sec("firmware").get("connections", c.download_connections))
        except ValueError:
            c.download_connections = 6
        if not 1 <= c.download_connections <= 16:
            c.download_connections = 6
        raw = sec("advanced").get("logCats", "").strip()
        if not raw or raw.startswith("@"):
            c.log_cats = []
        else:
            c.log_cats = [x.strip() for x in raw.split(",") if x.strip()]
        edition.set_ui_lang(c.resolved_lang())
        return c

    def save(self) -> None:
        parser = configparser.ConfigParser(interpolation=None)
        parser["setup"] = {"done": "true" if self.setup_done else "false"}
        parser["system"] = {
            "root": self.root,
            "firmwareFolder": self.firmware_folder,
            "guestLocale": self.guest_locale,
        }
        parser["display"] = {
            "panel": self.panel,
            "refresh": str(self.refresh),
            "port": str(self.port),
            "topHandle": "true" if self.top_handle else "false",
            "gpuAcceleration": "true" if self.gpu else "false",
        }
        parser["input"] = {
            "clipboard": "true" if self.clipboard else "false",
            "swapAltCmd": "true" if self.swap_alt_cmd else "false",
            "naturalScroll": "true" if self.natural_scroll else "false",
        }
        parser["files"] = {"share": self.share}
        parser["ui"] = {"theme": self.theme, "lang": self.lang}
        parser["firmware"] = {"connections": str(self.download_connections)}
        parser["advanced"] = {"logCats": "@Invalid()" if not self.log_cats else ", ".join(self.log_cats)}
        path = edition.config_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            parser.write(f)
        edition.set_ui_lang(self.resolved_lang())

    def effective_root(self) -> str:
        return self.root or edition.default_guest_root()

    def effective_firmware_folder(self) -> str:
        return self.firmware_folder or edition.default_firmware_dir()

    def installer_path(self) -> str:
        return os.path.join(self.effective_firmware_folder(), "InstallAssistant.pkg")

    def effective_port(self) -> int:
        return self.port or edition.DEFAULT_PORT

    def resolved_lang(self) -> str:
        return edition.resolve_lang(self.lang)
