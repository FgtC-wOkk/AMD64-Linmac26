# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepared-root helpers: GPU bundle, App cryptex/components and guest language.

Ports of the C++ host's GpuSupport.h, SystemComponents.cpp and GuestLocale.cpp, using
Python's os/xattr and plistlib so the PySide6 host keeps prepared roots in the same state.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess

from . import edition


def gpu_bundle_source() -> str:
    env = os.environ.get("AMD64_LINMAC26_GPU_BUNDLE") or os.environ.get("ILINUXAMD_GPU_BUNDLE", "")
    if env and os.path.isfile(os.path.join(env, "Contents", "Info.plist")):
        return env
    cands: list[str] = []
    libexec = os.environ.get("AMD64_LINMAC26_LIBEXEC") or os.environ.get("ILINUXAMD_LIBEXEC", "")
    if libexec:
        cands += [os.path.join(libexec, "..", "gpu"), os.path.join(libexec, "gpu")]
    cands += [
        os.path.join("/usr/lib", edition.PACKAGE_NAME, "gpu"),
        str(edition.apfelkern_dir().parent / "gpu-bundle"),
        str(edition.apfelkern_dir() / "gpu-bundle"),
    ]
    for d in cands:
        b = os.path.join(os.path.abspath(d), "reims-graphics.bundle")
        if os.path.isfile(os.path.join(b, "Contents", "Info.plist")):
            return b
    return ""


def _set_rootless_xattr(path: str) -> None:
    try:
        os.setxattr(path, "user.com.apple.rootless", b"KernelExtensionManagement")
    except OSError:
        pass


def _has_xattr(path: str, name: str) -> bool:
    try:
        os.getxattr(path, name)
        return True
    except OSError:
        return False


def ensure_gpu_bundle(root: str) -> bool:
    if not root or not os.path.isfile(os.path.join(root, "sbin", "launchd")):
        return False
    dst = os.path.join(root, "Library", "GPUBundles", "reims-graphics.bundle")
    src = gpu_bundle_source()
    if src:
        same = os.path.isfile(os.path.join(dst, "Contents", "MacOS", "reims-graphics"))
        if same:
            for dirpath, _dirs, files in os.walk(src):
                for f in files:
                    rel = os.path.relpath(os.path.join(dirpath, f), src)
                    to = os.path.join(dst, rel)
                    if not (os.path.isfile(to) and os.path.getsize(to) == os.path.getsize(os.path.join(dirpath, f))):
                        same = False
                        break
                if not same:
                    break
        if not same:
            shutil.rmtree(dst, ignore_errors=True)
            for dirpath, _dirs, files in os.walk(src):
                for f in files:
                    from_path = os.path.join(dirpath, f)
                    rel = os.path.relpath(from_path, src)
                    to = os.path.join(dst, rel)
                    os.makedirs(os.path.dirname(to), exist_ok=True)
                    try:
                        shutil.copy2(from_path, to)
                    except OSError:
                        return False
    if not os.path.isfile(os.path.join(dst, "Contents", "MacOS", "reims-graphics")):
        return False
    if not _has_xattr(dst, "user.com.apple.rootless"):
        _set_rootless_xattr(dst)
    for dirpath, dirs, files in os.walk(dst):
        for name in list(dirs) + list(files):
            p = os.path.join(dirpath, name)
            if not _has_xattr(p, "user.com.apple.rootless"):
                _set_rootless_xattr(p)
    return True


def _seed_applications(root: str) -> None:
    tmpl = os.path.join(root, "System", "Library", "Templates", "Data", "Applications")
    apps = os.path.join(root, "Applications")
    if not os.path.isdir(tmpl):
        return
    os.makedirs(apps, exist_ok=True)
    for name in os.listdir(tmpl):
        src = os.path.join(tmpl, name)
        dst = os.path.join(apps, name)
        if os.path.lexists(dst):
            continue
        try:
            if os.path.islink(src):
                os.symlink(os.readlink(src), dst)
            elif os.path.isdir(src):
                os.makedirs(dst, exist_ok=True)
            else:
                shutil.copy2(src, dst)
        except OSError:
            pass


def _run(cmd: list[str], timeout: float) -> int:
    try:
        return subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=timeout).returncode
    except (OSError, subprocess.SubprocessError):
        return -1


def ensure_app_components(root: str, installer: str, fwprep: str) -> tuple[bool, str]:
    """Return (ok, note). Missing installer/helpers leave the root untouched (ok=True)."""
    if not root or not os.path.isfile(os.path.join(root, "sbin", "launchd")):
        return True, ""
    note = ""
    safari = os.path.join(root, "System", "Cryptexes", "App", "System", "Applications",
                          "Safari.app", "Contents", "Info.plist")
    if not os.path.exists(safari):
        if not installer or not os.path.isfile(installer) or not fwprep:
            return True, edition.tr("未找到系统包或 fwprep，跳过应用组件补全",
                                    "Installer or fwprep missing; skipped app components")
        dest = os.path.join(root, "System", "Volumes", "Preboot", "Cryptexes", "App")
        os.makedirs(dest, exist_ok=True)
        rc = _run([fwprep, "intel", "-cryptex", dest, "-patch", "payloadv2/image_patches/cryptex-app",
                   installer], 300)
        if rc != 0:
            return False, edition.tr("App cryptex 解包失败", "Unpacking the App cryptex failed")
    _seed_applications(root)
    if fwprep and os.access(fwprep, os.X_OK):
        _run([fwprep, "intel", "-fix", root], 20)
        _run([fwprep, "intel", "-dock", root], 20)
        if not os.path.isfile(os.path.join(root, "System", "Library", "LaunchAgents",
                                           "com.apple.AppSSOAgent.plist")):
            _run([fwprep, "intel", "-launchd", root], 60)
    return True, note


def apply_guest_locale(root: str, code: str) -> tuple[bool, str]:
    """Write AppleLanguages / AppleLocale into the system and user GlobalPreferences."""
    if not root or not os.path.isdir(root):
        return False, edition.tr("系统目录不存在。", "The system folder does not exist.")
    if code == "en":
        languages = ["en-US", "en-GB"]
        locale = "en_US"
    else:
        languages = ["zh-Hans", "zh-Hans-001", "en-US"]
        locale = "zh_CN"
    paths = [
        os.path.join(root, "Library", "Preferences", ".GlobalPreferences.plist"),
        os.path.join(root, "Users", "darwin", "Library", "Preferences", ".GlobalPreferences.plist"),
    ]
    for path in paths:
        prefs: dict = {}
        try:
            with open(path, "rb") as f:
                loaded = plistlib.load(f)
            if isinstance(loaded, dict):
                prefs = loaded
        except (OSError, plistlib.InvalidFileException, ValueError):
            prefs = {}
        prefs["AppleLanguages"] = list(languages)
        prefs["AppleLocale"] = locale
        prefs.setdefault("AppleTextDirection", False)
        prefs.setdefault("CADeviceUseCIF10", False)
        prefs.setdefault("CAUseSWCursor", True)
        prefs.setdefault("CAEnableDeepFramebuffer", False)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".il-tmp"
            with open(tmp, "wb") as f:
                plistlib.dump(prefs, f, fmt=plistlib.FMT_XML)
            os.chmod(tmp, 0o644)
            os.replace(tmp, path)
        except OSError as e:
            return False, str(e)
    return True, ""


def guest_locale_in_root(root: str) -> str:
    path = os.path.join(root, "Users", "darwin", "Library", "Preferences", ".GlobalPreferences.plist")
    try:
        with open(path, "rb") as f:
            prefs = plistlib.load(f)
        loc = prefs.get("AppleLocale", "")
        if isinstance(loc, str):
            if loc.startswith("zh"):
                return "zh"
            if loc.startswith("en"):
                return "en"
    except (OSError, plistlib.InvalidFileException, ValueError):
        pass
    return ""
