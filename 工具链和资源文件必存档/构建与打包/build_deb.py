#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the single iLinuxAMD application package (version XX.XX, e.g. 00.10).

Delivery layout (the user's own fixed folders — never create other folders here):
  产物作品储存与交付/
    软件包/ilinuxamd_XX.XX_amd64.deb   the ONE application package (~21 MB)
    系统包/InstallAssistant.pkg        macOS 26 system package file, separate (18.39 GB)
    SHA256SUMS                         hashes of the two files above

History folders that the user keeps inside 软件包/ or 系统包/ (e.g. "v00.01 包") are never touched.
Release notes and usage text are written to 工程区域/docs/, and README is inside the .deb
(/usr/share/doc/ilinuxamd/README.txt) — never placed into 软件包/ or 系统包/.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

VERSION = "00.10"
ARCH = "amd64"
PKG_NAME = "ilinuxamd"
APP_BIN = "ilinuxamd"
INSTALLER_NAME = "InstallAssistant.pkg"
MACOS_PKG_SIZE = 18_388_869_343
MACOS_PKG_SHA256 = "3d9551b7a18c1fa2f86e7002a132ec3db34d7915fa842cb1e890480b51be4ef3"

ROOT = Path(__file__).resolve().parents[2]
# Resolve the engineering folder by content: a desktop rename may change its name
# (e.g. "工程区域" -> "工程区域 (1)") while the build must keep working.
PROJECT = next((p for p in (ROOT / "工程区域", *sorted(ROOT.glob("工程区域*")))
                if (p / "engine" / "apfelkern" / "ilinuxamd").is_dir()), ROOT / "工程区域")
ENGINE = PROJECT / "engine" / "apfelkern"
BUILD = ENGINE / "build"
GPU_BIN = PROJECT / "engine" / "gpu-host" / "bin"
GPU_BUNDLE = PROJECT / "engine" / "gpu-bundle" / "reims-graphics.bundle"
GPU_LICENSES = PROJECT / "engine" / "gpu-host" / "licenses"
OUT_ROOT = ROOT / "产物作品储存与交付"
WORK = PROJECT / ".packaging-work"
DOCS = PROJECT / "docs"

SOFTWARE_DIR = OUT_ROOT / "软件包"
SYSTEM_PKG_DIR = OUT_ROOT / "系统包"


def run(cmd, cwd=None, check=True, capture=False):
    if capture:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
        if check and p.returncode != 0:
            raise RuntimeError(f"Command failed: {' '.join(map(str, cmd))}\n{p.stdout}\n{p.stderr}")
        return p.stdout
    p = subprocess.run(cmd, cwd=cwd, check=check)
    return p.returncode


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(8 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def write_exec(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def write_file(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o644)


# Real runtime floors of our binaries (measured with objdump, not the build host's versions),
# so the package stays installable on older Debian/Ubuntu releases:
#   GLIBC_2.34, GLIBCXX_3.4.26 (GCC 9), CXXABI_1.3.9, Qt 6.4 (Ubuntu 24.04 / Debian 13 era).
# dpkg-shlibdeps would pin the build host's versions (e.g. libc6 >= 2.43) and shut out every
# older distribution, so the version floors are declared here and shlibdeps only supplies
# the list of libraries.
DEPENDENCY_FLOORS = {
    "libc6": "2.34",
    "libgcc-s1": "3.0",
    "libstdc++6": "9",
}
QT_FLOOR = "6.4"
QT_LIBRARIES = ("libqt6core6", "libqt6gui6", "libqt6widgets6", "libqt6network6", "libqt6dbus6")


def shlibs_depends(paths: list[Path]) -> str:
    tmp = WORK / "shlibdeps"
    (tmp / "debian").mkdir(parents=True, exist_ok=True)
    (tmp / "debian" / "control").write_text(
        "Source: ilinuxamd\nSection: system\nPriority: optional\n"
        "Maintainer: iLinuxAMD Project <ilinuxamd@localhost>\n\n"
        f"Package: {PKG_NAME}\nArchitecture: {ARCH}\nDescription: helper\n helper\n",
        encoding="utf-8")
    out = run(["dpkg-shlibdeps", "-O", *[str(p) for p in paths]], cwd=tmp, capture=True)
    raw = ""
    for line in out.splitlines():
        if line.startswith("shlibs:Depends="):
            raw = line.split("=", 1)[1].strip()
    items = [i.strip() for i in raw.split(",") if i.strip()]
    fixed: list[str] = []
    for item in items:
        name = item.split("(")[0].strip()
        base = name[:-3] if name.endswith("t64") else name
        if base in DEPENDENCY_FLOORS:
            fixed.append(f"{base} (>= {DEPENDENCY_FLOORS[base]})")
        elif base in QT_LIBRARIES:
            # Debian 13+/Ubuntu 24.04+ ship the time_t transition packages (…6t64);
            # Debian 12/Ubuntu 22.04 ship the classic names. Accept both.
            fixed.append(f"{base}t64 (>= {QT_FLOOR}) | {base} (>= {QT_FLOOR})")
        else:
            fixed.append(item)
    return ", ".join(fixed) if fixed else "libc6 (>= 2.34)"


DESKTOP = """[Desktop Entry]
Type=Application
Name=iLinuxAMD
GenericName=macOS 26 Desktop
GenericName[zh_CN]=macOS 26 桌面
Comment=Run macOS 26 natively in an ordinary Linux window (iDroid-style flow)
Comment[zh_CN]=在 Linux 普通窗口原生运行 macOS 26（iDroid 风格流程）
Exec=/usr/bin/ilinuxamd
Icon=ilinuxamd
StartupWMClass=org.ilinuxamd.App
Categories=System;Emulator;
Keywords=macOS;Apple;iDroid;ikernel;desktop;
StartupNotify=true
"""

METAINFO = f"""<?xml version="1.0" encoding="UTF-8"?>
<component type="desktop-application">
  <id>org.ilinuxamd.App</id>
  <name>iLinuxAMD</name>
  <summary>Run macOS 26 natively in a Linux window (iDroid-style flow)</summary>
  <summary xml:lang="zh-CN">在 Linux 普通窗口原生运行 macOS 26（iDroid 风格流程）</summary>
  <metadata_license>CC0-1.0</metadata_license>
  <project_license>GPL-3.0-or-later</project_license>
  <developer_name>iLinuxAMD contributors</developer_name>
  <url type="homepage">https://idroid.run/</url>
  <content_rating type="oars-1.1"/>
  <description>
    <p>iLinuxAMD brings Apple's macOS 26 user space to x86_64 Linux inside one ordinary desktop window, with an outer setup guide and settings modelled after iDroid. The macOS system package is imported from a separate InstallAssistant.pkg file or downloaded from Apple in the first-run guide.</p>
    <p xml:lang="zh-CN">iLinuxAMD 在 Linux 桌面的普通窗口里原生运行 Apple macOS 26 用户空间。macOS 系统包作为独立的 InstallAssistant.pkg 文件与软件包分开保存：在首次向导里导入本机文件（文件位置任意）或从 Apple 下载即可。</p>
  </description>
  <launchable type="desktop-id">org.ilinuxamd.App.desktop</launchable>
  <provides><binary>{APP_BIN}</binary></provides>
  <categories><category>System</category><category>Utility</category></categories>
  <releases>
    <release version="{VERSION}" date="2026-12-31">
      <description>
        <p>v{VERSION}: one single application package (ilinuxamd / iLinuxAMD) delivered as DEB + separate system package. Fixes About This Mac from the Apple menu, live wallpaper preview thumbnails in Wallpaper settings (IOSurface extended pixels, plane offsets/base, CoreVideo bulk/YCC attachments and out-of-line IOSurface replies), and Safari video/page crashes (thread_info scheduling flavors and new-thread port publication so VideoToolbox/AppleH264SW decodes H.264 video; Safari pages and downloads work in testing). Material 3 front end and a Storage &amp; data settings page. Real Metal compositor and Liquid Glass via GPU acceleration. Display modes, single pointer, Dock entries for Apps/Safari, macOS data-volume preparation fixes, AppleCredentialManager protocol support in the kernel, and working user-name/password authorization in Users &amp; Groups.</p>
      </description>
    </release>
    <release version="00.03" date="2026-12-30">
      <description>
        <p>v00.03: firmware page redesigned (download/import), Storage &amp; data settings page, Material 3 front end, GPU acceleration switch.</p>
      </description>
    </release>
    <release version="00.02" date="2026-12-30">
      <description>
        <p>v00.02: GPU acceleration (reims-vgpu + metal2vulkan through Vulkan): WindowServer Metal compositor and real Liquid Glass.</p>
      </description>
    </release>
    <release version="00.01" date="2026-12-29">
      <description>
        <p>Initial release v00.01: real macOS 26 (26.7.3) via ikernel in an ordinary window on GNOME 51.</p>
      </description>
    </release>
  </releases>
</component>
"""

COPYRIGHT = """Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: iLinuxAMD
Source: local build

Files: *
Copyright: 2026 iLinuxAMD contributors; Apfelkern and iDroid contributors (engine)
License: GPL-3.0+
 This program is free software: you can redistribute it and/or modify it under the
 terms of the GNU General Public License as published by the Free Software
 Foundation, either version 3 of the License, or (at your option) any later version.
 On Debian systems the complete text of the GNU General Public License version 3
 can be found in /usr/share/common-licenses/GPL-3.
 .
 iDroid and Apfelkern are licensed under GPL-3.0-or-later. Qt 6 is licensed under LGPL-3.0.
 The GPU acceleration components (gpu-host, reims-graphics.bundle) build on reims-vgpu and
 metal2vulkan, each dual-licensed GPL-2.0-or-later or LGPL-3.0-or-later (their license texts
 are in /usr/share/doc/ilinuxamd/third-party/). The Vulkan driver is the system's Mesa package.
 Icons are original artwork for iLinuxAMD. Apple, macOS, Finder and related names are
 trademarks of Apple Inc. macOS firmware is Apple's software and is not covered by GPL-3.0;
 it is subject to Apple's software license agreement (private use only).
"""

USAGE = f"""iLinuxAMD v{VERSION}（软件包，包名 {PKG_NAME}，应用名 iLinuxAMD）
===============================================

一、交付物（就两样东西，分开放在两个文件夹里）
  1. 软件包/ilinuxamd_{VERSION}_amd64.deb —— 应用主程序（约 21 MB，包名 ilinuxamd）。
     双击它，系统的软件安装器会打开，点“安装”即可（安装/升级/卸载都由系统管理）。
  2. 系统包/InstallAssistant.pkg —— macOS 26.7.3（25G342）系统包文件（约 18.4 GB）。
     它与主程序 DEB 分开存放，不塞进 DEB，也不切分片 DEB。

二、第一次打开怎么用系统包
  1. 在应用菜单打开 iLinuxAMD，跟随向导到“macOS 26 固件”页。
  2. 两种获取方式任选：
     - 导入系统包文件…（推荐，离线可用）：点它会打开系统的文件选择窗口，
       在“系统包”文件夹里选中 InstallAssistant.pkg（文件放在任何位置都可以）。
       应用会核对大小与 SHA-256，然后复制一份到自己的数据目录：
         ~/.local/share/ilinuxamd/firmware/InstallAssistant.pkg
     - 从 Apple 下载：在线下载系统包（支持暂停、继续、断点续传与连接数设置）。
  3. 就绪后点“开始准备 macOS 26”，等待解包完成，再点“下一步 → 启动 macOS”。

三、数据放在哪、怎么管理（清晰明了）
  - 系统包：~/.local/share/ilinuxamd/firmware/InstallAssistant.pkg
  - 解包后的系统：~/.local/share/ilinuxamd/system/root
  - 配置：~/.config/ilinuxamd/standard.conf
  - 日志：~/.local/share/ilinuxamd/logs/
  - 打开设置（Ctrl+Alt+,）→“存储与数据”：可以直接看到每一项的准确路径和占用大小，
    一键打开目录、删除系统包（释放约 18.4 GB）、删除已准备系统（释放约 27 GB）、
    清理未完成的安装临时文件。卸载应用不会自动删除你的个人数据，可先在此清理。

四、其他功能与限制
  - 真实 GPU 加速与 Liquid Glass：默认开启（需要 Vulkan 驱动，包依赖 mesa-vulkan-drivers），
    可在 设置 → 显示与图形 中关闭（退回软件绘制）。
  - 显示：支持在宿主设置中填写起始分辨率/刷新率，也支持在访客“系统设置 → 显示器”中切换显示模式（已实测 1440×900 ↔ 1280×800 实时切换）。
  - 帧率：120 Hz 下面板时钟按刷新率驱动 WindowServer，快速操作/指针移动约 100 帧/秒；拖动窗口约 44–90 帧/秒波动（继续优化中）。
  - 桌面：Dock 默认包含启动台（Apps）与 Safari 图标；访客输入只有一个宿主指针（不叠加系统鼠标）。
  - 共享剪贴板、共享文件夹、拖文件进窗口、拖入 .dmg/.xip 安装应用。
  - macOS 内账户为 darwin；钥匙串/管理员授权密码是 darwin（若手工改过请用新密码）。
  - 暂未接入声音播放、Spotlight 与摄像头；动态/航拍壁纸不可用（其导出守护进程已禁用，不再有崩溃弹窗；静态壁纸与玻璃效果正常）。
  - “用户与群组”里的改名和改密码已可用：管理员授权弹窗输入密码即可通过，ACM 上下文数据
    按客户端库的协议存取（详见 工程区域/docs/版本路线与已知限制.md）。
  - Safari：从 Dock 或 /Applications/Safari.app 可正常启动并渲染网页（含 WebContent 与 JavaScript）；H.264 视频可正常解码播放，页面不再因 GPU 进程崩溃显示“重复出现问题”，下载文件保存到 ~/Downloads。
  - 左上角苹果菜单“关于本机”：点击后弹出 macOS 关于本机窗口（处理器/内存/启动磁盘/序列号/“更多信息…”）。
  - 壁纸：系统设置 → 壁纸 中“动态壁纸”一行的缩略图正常显示彩色预览（红杉/太浩湖/Macintosh/索诺马）；动态/航拍壁纸本身仍不可用（导出守护进程已禁用）。

五、开源与许可
  - 本项目以 GPL-3.0-or-later 发布（部分文件为 MIT，见源文件 SPDX 头）；第三方组件许可见
    /usr/share/doc/ilinuxamd/third-party/ 与仓库 THIRD_PARTY_NOTICES.md。
  - 源码与开发指南：仓库根 README.md、CONTRIBUTING.md 与 工程区域/docs/架构说明.md。
  - 本项目不包含、不分发 Apple 固件或系统镜像；macOS 相关名称与商标归 Apple Inc. 所有。
"""

def postinst_scripts(dirpath: Path) -> None:
    write_exec(dirpath / "DEBIAN" / "postinst", """#!/bin/sh
set -e
if [ -x /usr/bin/gtk-update-icon-cache ]; then
  gtk-update-icon-cache -f -q /usr/share/icons/hicolor 2>/dev/null || true
fi
if [ -x /usr/bin/update-desktop-database ]; then
  update-desktop-database -q /usr/share/applications 2>/dev/null || true
fi
exit 0
""")
    write_exec(dirpath / "DEBIAN" / "postrm", """#!/bin/sh
set -e
if [ "$1" = "remove" ] || [ "$1" = "upgrade" ]; then
  if [ -x /usr/bin/gtk-update-icon-cache ]; then
    gtk-update-icon-cache -f -q /usr/share/icons/hicolor 2>/dev/null || true
  fi
  if [ -x /usr/bin/update-desktop-database ]; then
    update-desktop-database -q /usr/share/applications 2>/dev/null || true
  fi
fi
exit 0
""")


def render_pngs(staging_root: Path) -> None:
    if shutil.which("inkscape") is None:
        return
    svg = ENGINE / "ilinuxamd" / "assets" / "ilinuxamd.svg"
    for size in (48, 128, 256):
        out = staging_root / f"usr/share/icons/hicolor/{size}x{size}/apps/ilinuxamd.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        run(["inkscape", "--export-type=png", f"--export-width={size}", f"--export-height={size}",
             f"--export-filename={out}", str(svg)], capture=True)


def _rmtree(path: Path) -> None:
    for e in os.scandir(path):
        if e.is_dir(follow_symlinks=False):
            _rmtree(Path(e.path))
        else:
            os.unlink(e.path)
    os.rmdir(path)


def build_package() -> Path:
    stage = WORK / "pkg"
    pkg_dir = stage / PKG_NAME
    if pkg_dir.exists():
        _rmtree(pkg_dir)
    pkg_dir.mkdir(parents=True)

    exe_out = pkg_dir / "usr/bin" / APP_BIN
    exe_out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(BUILD / "bin" / APP_BIN, exe_out)
    exe_out.chmod(0o755)

    libexec = pkg_dir / "usr/lib" / PKG_NAME / "libexec"
    libexec.mkdir(parents=True)
    helpers = [
        (BUILD / "kernel" / "ikernel", "ikernel"),
        (BUILD / "host" / "fwprep", "fwprep"),
        (BUILD / "guest-session" / "apfelkern-session", "apfelkern-session"),
        (BUILD / "bin" / "ikernel-stub", "ikernel-stub"),
        (BUILD / "kernel" / "p0probe", "p0probe"),
        (GPU_BIN / "gpu-host", "gpu-host"),
        (GPU_BIN / "reims-vgpu-compile", "reims-vgpu-compile"),
    ]
    for src, name in helpers:
        if not src.is_file():
            raise RuntimeError(f"Missing built helper: {src}. Build engine first.")
        dst = libexec / name
        shutil.copy2(src, dst)
        dst.chmod(0o755)

    gpu_dst = pkg_dir / "usr/lib" / PKG_NAME / "gpu" / "reims-graphics.bundle"
    if not (GPU_BUNDLE / "Contents" / "Info.plist").is_file():
        raise RuntimeError(f"Missing GPU bundle: {GPU_BUNDLE}")
    shutil.copytree(GPU_BUNDLE, gpu_dst)
    for f in gpu_dst.rglob("*"):
        if f.is_file():
            f.chmod(0o755 if f.name == "reims-graphics" else 0o644)

    third_party = pkg_dir / f"usr/share/doc/{PKG_NAME}/third-party"
    third_party.mkdir(parents=True, exist_ok=True)
    if GPU_LICENSES.is_dir():
        for lic in sorted(GPU_LICENSES.iterdir()):
            if lic.is_file():
                shutil.copy2(lic, third_party / lic.name)

    write_file(pkg_dir / "usr/share/applications/org.ilinuxamd.App.desktop", DESKTOP)
    write_file(pkg_dir / "usr/share/metainfo/org.ilinuxamd.App.metainfo.xml", METAINFO)
    assets = ENGINE / "ilinuxamd" / "assets"
    write_file(pkg_dir / "usr/share/icons/hicolor/scalable/apps/ilinuxamd.svg",
               (assets / "ilinuxamd.svg").read_text(encoding="utf-8"))
    render_pngs(pkg_dir)

    doc_dir = pkg_dir / f"usr/share/doc/{PKG_NAME}"
    write_file(doc_dir / "copyright", COPYRIGHT)
    write_file(doc_dir / "README.txt", USAGE)
    changelog = (f"{PKG_NAME} ({VERSION}) unstable; urgency=medium\n\n"
                 "  * About This Mac: the session program (loginwindow replacement) now handles the\n"
                 "    Apple Event aevt/abtm and shows the About This Mac window.\n"
                 "  * Wallpaper settings: live wallpaper preview thumbnails decode in color.\n"
                 "  * IOSurface: extended plane pixels, plane base/offset and CoreVideo bulk/YCC\n"
                 "    attachments; IOSurfaceRoot out-of-line replies.\n"
                 "  * Safari: H.264 video pages no longer crash WebKit.GPU (AppleH264SW);\n"
                 "    thread_info policy flavors 10-12 and new-thread port publication are fixed.\n"
                 "  * Version 00.10.\n\n"
                 " -- iLinuxAMD <ilinuxamd@localhost>  Thu, 01 Jan 2027 18:30:00 +0800\n")
    (doc_dir / "changelog.Debian.gz").parent.mkdir(parents=True, exist_ok=True)
    (doc_dir / "changelog.Debian.gz").write_bytes(gzip.compress(changelog.encode("utf-8")))

    depends = shlibs_depends([exe_out, libexec / "fwprep", libexec / "gpu-host",
                              libexec / "reims-vgpu-compile"])
    if "mesa-vulkan-drivers" not in depends:
        depends += ", mesa-vulkan-drivers"
    size_kb = sum(f.stat().st_size for f in pkg_dir.rglob("*") if f.is_file()) // 1024

    control = f"""Package: {PKG_NAME}
Version: {VERSION}
Section: system
Priority: optional
Architecture: {ARCH}
Installed-Size: {size_kb}
Depends: {depends}
Maintainer: iLinuxAMD Project <ilinuxamd@localhost>
Description: iDroid-style macOS 26 desktop in an ordinary Linux window
 Runs Apple's macOS 26 (x86_64 user space) natively on x86_64 Linux via ikernel,
 with an iDroid-style first-run guide, Material 3 interface, Mac bar and settings.
 . Delivered as one application DEB plus a separate InstallAssistant.pkg system
 package file; import the system package in the first-run guide or download from Apple.
"""
    write_file(pkg_dir / "DEBIAN" / "control", control)
    postinst_scripts(pkg_dir)

    desk_file = pkg_dir / "usr/share/applications/org.ilinuxamd.App.desktop"
    meta_file = pkg_dir / "usr/share/metainfo/org.ilinuxamd.App.metainfo.xml"
    if shutil.which("desktop-file-validate"):
        run(["desktop-file-validate", str(desk_file)])
    if shutil.which("appstreamcli"):
        run(["appstreamcli", "validate", str(meta_file)], capture=True)
        print("[appstream] validated org.ilinuxamd.App.metainfo.xml")

    SOFTWARE_DIR.mkdir(parents=True, exist_ok=True)
    deb_path = SOFTWARE_DIR / f"{PKG_NAME}_{VERSION}_{ARCH}.deb"
    if deb_path.exists():
        os.unlink(deb_path)
    run(["dpkg-deb", "--root-owner-group", "--build", str(pkg_dir), str(deb_path)])
    return deb_path


RELEASE_NOTES = f"""# iLinuxAMD v{VERSION} 发行说明

## 这一版的变化（v00.09 → v00.10）

- **苹果菜单“关于本机”恢复**：会话程序（`loginwindow` 替代）用 AE.framework / HIToolbox 注册
  `aevt/abtm` Apple Event 处理并向 appleeventsd 登记为系统进程，点击左上角苹果菜单的
  “关于本机”会弹出 macOS 关于本机窗口（MacBook Pro / 内存 / 启动磁盘 / 序列号 /
  macOS Tahoe 26.7.3 / 更多信息…）。
- **系统设置壁纸预览全黑修复**：内核 IOSurface 支持扩展像素（`IOSurfacePlaneExtendedPixelsOn*`）、
  平面 `IOSurfacePlaneBase/Offset` 与行对齐布局；补齐 CoreVideo 附件（键值表 `get/set/remove`、
  bulk 附件与 YCbCr 矩阵/primaries/transfer 清除、`kIOSurfaceMethodSetCoreVideoBridgedKeys` 接受）；
  IOSurfaceRoot 支持大输出 out-of-line 回复。`ImageIO` 小尺寸 HEIC（红杉/太浩湖/Macintosh 等
  壁纸缩略图）恢复解码，壁纸设置页“动态壁纸”一行缩略图显示彩色预览。
- **Safari 页面崩溃 / 视频“重复出现问题”修复**：
  - 内核 `thread_info` 补齐 `THREAD_SCHED_TIMESHARE_INFO`(10)、`THREAD_SCHED_RR_INFO`(11)、
    `THREAD_SCHED_FIFO_INFO`(12)（此前仅支持 3/4/5，返回 `KERN_INVALID_ARGUMENT`）。
  - `bsdthread_create` 在返回前等待新宿主线程完成 `ThreadHost` / TSD / 线程端口发布，消除父线程
    紧接着查询 `thread_info(port)` 的竞争窗口（此前找不到线程同样返回无效参数）。
  - 两处问题叠加使 `VideoToolbox` / `AppleH264SW`（H.264 软件解码器）线程池创建失败并释放仍在
    运行的线程上下文，触发 `com.apple.WebKit.GPU` 崩溃与页面“重复出现问题”。修复后：本地 H.264
    测试页在 Safari 中正常播放；百度、微博首页完整加载；Safari 下载文件正确保存到 `~/Downloads`。
- **保持**：Dock 的 Apps 按钮与 Safari 图标去重、元宝/WorkBuddy 启动（前轮修复）、
  wallpaperexportd 禁用与会话替换、显示模式实时切换、单一软件包交付结构、MD3 前端、GPU 加速开关
  与用户/群组授权。

## 安装与使用

1. 双击 `软件包/ilinuxamd_{VERSION}_amd64.deb`，在系统软件安装器中点“安装”（旧版会正常升级）。
2. 打开应用菜单里的 **iLinuxAMD**，在固件页导入 `系统包/InstallAssistant.pkg` 或“从 Apple 下载”，然后“开始准备 macOS 26”→“启动 macOS”。

## 限制与说明

- 首次准备需要约 28 GB 可用空间（系统包约 18.4 GB + 解包后系统约 27 GB）。
- 需要 x86_64（AVX2、syscall user dispatch）与 Vulkan 驱动（无 Vulkan 设备自动退回软件显示）。
- 窗口拖动帧率实测约 44–90 fps 波动（快速指针更新约 100 fps），尚未稳定达到 80–120 fps；UI 控件移动时的闪烁/空缺感仍受 WindowServer 合成与 GPU 降级路径限制。
- 暂未接入声音、Spotlight 与摄像头；动态/航拍壁纸不可用（其导出守护进程已禁用，设置页动态壁纸缩略图预览已恢复）；静态壁纸与玻璃效果正常；macOS 内默认密码 `darwin`（若改过请用新密码）。macOS 系统包仅限本机私有使用。
- 测试中 B 站首页主体/横幅正常但部分推荐卡片停留在骨架占位，尚未定位；`OpenGL` 辅助服务 CVMServer 启动时仍会 signal 11 退出一次（不影响 Safari 视频/页面与下载测试）。
"""

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--firmware-pkg", default=str(Path.home() / ".local/share/ilinuxamd/firmware/InstallAssistant.pkg"),
                    help="Source InstallAssistant.pkg hard-linked into 系统包/")
    args = ap.parse_args()

    WORK.mkdir(parents=True, exist_ok=True)
    DOCS.mkdir(parents=True, exist_ok=True)
    SOFTWARE_DIR.mkdir(parents=True, exist_ok=True)
    SYSTEM_PKG_DIR.mkdir(parents=True, exist_ok=True)

    print("=== Building single application package ilinuxamd -> 软件包/ ===", flush=True)
    deb_path = build_package()
    # The delivery folder holds only the current package: drop earlier versions of the app DEB.
    for stale in SOFTWARE_DIR.glob(f"{PKG_NAME}_*_{ARCH}.deb"):
        if stale != deb_path:
            stale.unlink()
    print(f"Built {deb_path}")
    # The staging tree is a build artefact: drop it so the engineering tree stays lean.
    staging = WORK / "pkg"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    shlib_stage = WORK / "shlibdeps"
    if shlib_stage.exists():
        shutil.rmtree(shlib_stage, ignore_errors=True)

    pkg_src = Path(args.firmware_pkg).expanduser()
    if not pkg_src.is_file() or pkg_src.stat().st_size != MACOS_PKG_SIZE:
        raise SystemExit(f"Invalid source macOS system package: {pkg_src}")
    if sha256_file(pkg_src) != MACOS_PKG_SHA256:
        raise SystemExit(f"SHA-256 mismatch for {pkg_src}")
    pkg_dst = SYSTEM_PKG_DIR / INSTALLER_NAME
    if pkg_dst.exists():
        if not os.path.samefile(pkg_dst, pkg_src):
            os.unlink(pkg_dst)
    if not pkg_dst.exists():
        try:
            os.link(pkg_src, pkg_dst)
        except OSError:
            shutil.copy2(pkg_src, pkg_dst)
    print(f"[system-package] {pkg_dst} ({MACOS_PKG_SIZE} bytes, verified)")

    write_file(DOCS / f"发行说明-v{VERSION}.md", RELEASE_NOTES)
    write_file(DOCS / f"使用说明-v{VERSION}.txt", USAGE)
    lines = [f"{sha256_file(deb_path)}  {deb_path.relative_to(OUT_ROOT)}",
             f"{sha256_file(pkg_dst)}  {pkg_dst.relative_to(OUT_ROOT)}"]
    (OUT_ROOT / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("SHA256SUMS written to", OUT_ROOT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
