#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# iLinuxAMD 一键可复现构建（免 root）
# 用法：
#   bash 工具链和资源文件必存档/构建与打包/一键构建.sh              # 只编译引擎和宿主（快）
#   bash 工具链和资源文件必存档/构建与打包/一键构建.sh --packages   # 编译并打包：软件包/ilinuxamd_<版本>_amd64.deb + 系统包/InstallAssistant.pkg
#   bash 工具链和资源文件必存档/构建与打包/一键构建.sh --verify     # 编译、打包并运行完整验收
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# 工程区域目录名可能被桌面重命名（如追加 " (1)"），按内容定位而不写死名称。
PROJECT="$ROOT/工程区域"
if [ ! -d "$PROJECT/engine/apfelkern/ilinuxamd" ]; then
  for _d in "$ROOT"/工程区域*; do
    if [ -d "$_d/engine/apfelkern/ilinuxamd" ]; then PROJECT="$_d"; break; fi
  done
fi
TC="$ROOT/工具链和资源文件必存档/工具链"
SRC="$PROJECT/engine/apfelkern"
export PATH="$TC/go/bin:$PATH"
export GOPATH="$TC/gopath"
export GOCACHE="$ROOT/工具链和资源文件必存档/工具链/gocache"
export GOPROXY="https://goproxy.cn,https://mirrors.aliyun.com/goproxy,direct"
export ANDROID_NDK="$TC/android-ndk-r27c"
export LD64="$TC/lld/ld64.lld"

MODE="${1:-compile}"

echo "== 1/4 编译 Qt 窗口宿主（单一目标 ilinuxamd）与 stub"
cmake -S "$SRC" -B "$SRC/build" -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build "$SRC/build"

echo "== 2/4 编译 x86_64 ikernel 与 p0probe（NDK 静态 bionic）"
sh "$SRC/scripts/build-kernel.sh"

echo "== 3/4 编译 fwprep（Go）与 apfelkern-session（ld64.lld）"
sh "$SRC/scripts/build-fwprep.sh"
sh "$SRC/scripts/build-session.sh"

echo "== 4/4 打包"
case "$MODE" in
  --packages) python3 -u "$ROOT/工具链和资源文件必存档/构建与打包/build_deb.py" ;;
  --verify)   python3 -u "$ROOT/工具链和资源文件必存档/构建与打包/build_deb.py"
              python3 -u "$PROJECT/tests/verify_release.py" ;;
  *)          echo "仅编译完成。如需打包请加 --packages，打包并验收请加 --verify。" ;;
esac
