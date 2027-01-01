# SPDX-License-Identifier: GPL-3.0-or-later
"""Product identity, default paths and localized text helpers."""

from __future__ import annotations

import os
from pathlib import Path

VERSION = "00.12"
PRODUCT_NAME = "AMD64 Linmac26"
PACKAGE_NAME = "amd64-linmac26"
DESKTOP_ID = "org.amd64linmac26.App"
ICON_NAME = "amd64-linmac26"
CONFIG_DIR = "amd64-linmac26"
CONFIG_FILE = "standard.conf"
DATA_FOLDER = "amd64-linmac26"
# Names used before the v00.12 rename; migrate_legacy_dirs moves them out of the way.
LEGACY_CONFIG_DIR = "ilinuxamd"
LEGACY_DATA_FOLDER = "ilinuxamd"
DEFAULT_PORT = 27042
LICENSE_ID = "GPL-3.0-or-later"
REPO_URL = "https://github.com/WOKKWQX/AMD64-Linmac26"

_lang = "zh"


def migrate_legacy_dirs() -> None:
    """Move the data and config folders of a pre-rename install to the new names.

    Only runs when the new folder does not exist yet, so an existing install is never
    overwritten; the big system package and prepared root move with one rename inside
    the same home directory.
    """
    home = os.path.expanduser("~")
    data_base = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    cfg_base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    for base, old, new in ((data_base, LEGACY_DATA_FOLDER, DATA_FOLDER),
                           (cfg_base, LEGACY_CONFIG_DIR, CONFIG_DIR)):
        old_path, new_path = os.path.join(base, old), os.path.join(base, new)
        if os.path.isdir(old_path) and not os.path.exists(new_path):
            try:
                os.rename(old_path, new_path)
            except OSError:
                pass


def data_dir() -> str:
    """The application's data folder (mirrors QStandardPaths GenericDataLocation)."""
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, DATA_FOLDER)


def config_path() -> str:
    """The settings file (mirrors QStandardPaths GenericConfigLocation)."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, CONFIG_DIR, CONFIG_FILE)


def default_guest_root() -> str:
    return os.path.join(data_dir(), "system", "root")


def default_firmware_dir() -> str:
    return os.path.join(data_dir(), "firmware")


def ui_lang() -> str:
    return _lang


def set_ui_lang(code: str) -> None:
    global _lang
    _lang = "en" if code == "en" else "zh"


def is_chinese() -> bool:
    return _lang != "en"


def tr(zh: str, en: str | None = None) -> str:
    """Localized literal: tr("中文", "English")."""
    if _lang == "en":
        return en if en is not None else zh
    return zh


def resolve_lang(lang: str) -> str:
    if lang in ("zh", "en"):
        return lang
    loc = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return "zh" if loc.lower().startswith("zh") else "en"


def package_dir() -> Path:
    return Path(__file__).resolve().parent


def apfelkern_dir() -> Path:
    return package_dir().parent
