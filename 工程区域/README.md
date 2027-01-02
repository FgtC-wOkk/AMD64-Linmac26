# 工程区域说明（AMD64 Linmac26）

本目录是项目的**唯一源码存放处**（规范见仓库根 `AGENTS.md`）。下面说明每个子目录的职责、
哪些内容是可再生的临时产物、以及从改动到交付的标准工作流。

相关文档：仓库根 [README.md](../README.md)（项目总览与快速开始）、[CONTRIBUTING.md](../CONTRIBUTING.md)
（贡献流程与代码规范）、[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)（第三方许可）；
本目录 `docs/架构说明.md`（组件、协议与数据流）、`docs/根因收口与契约化方案.md`（修复判类、根因结论与契约化整改方案）、`docs/工程意识与教训.md`（工程准则、已核实的教训台账与对外扩展缺口）、`docs/Git工作流规范.md`（Issue → 分支 → PR → Squash 合并 → 发布的推进规范）、`docs/软件工程方向.md`（往后若干版本的工程路线、阶段退出条件与取舍）。

## 目录职责

| 路径 | 职责 | 可再生？ |
| --- | --- | --- |
| `engine/apfelkern/` | 引擎工作副本（ikernel / fwprep / apfelkern-session / PySide6 宿主前端 `amd64_linmac26_py/`；旧 C++ 宿主 `ilinuxamd/` 为参考实现），来源是 `源代码资产/` 的只读资产 | 否（源码） |
| `engine/apfelkern/build/` | 引擎与宿主端的 CMake/Ninja 构建树 | 是（可 `ninja -C build` 重建） |
| `engine/gpu-host/` | GPU 宿主进程 `gpu-host`、着色器编译助手 `reims-vgpu-compile` 与第三方许可文本（发布用二进制，去调试符号） | 否（发布件） |
| `engine/gpu-bundle/` | 访客侧 Metal 插件 `reims-graphics.bundle`（随 DEB 安装到系统目录） | 否（发布件） |
| `.gpu-work/src/`、`dl/` | GPU 栈上游源码与离线下载缓存（reims-vgpu / metal2vulkan），用于离线重建 `gpu-host` | 否（离线重建需要） |
| `.gpu-work/symcache.py`、`symroot/` | 访客系统符号解析工具与符号库（排查 macOS 内部行为用） | 否（开发工具） |
| `tests/` | 自动化验收脚本（`verify_release.py`、`check_hygiene.py`、L2 无固件验收 `l2_acceptance.py`、宿主纯 Python 单测 `test_host_py.py`、仿真边界账本导出 `export_sim_ledger.py`、类登记号与单点适配例外台账 `class-registry.md` 等）与验收报告 | 否 |
| `docs/` | 版本路线、发行说明、使用说明、兼容性矩阵、根因收口与契约化方案、工程意识与教训、Git 工作流规范、软件工程方向、界面截图 | 否 |
| `scripts/` | 辅助脚本（如 `fetch_pkg.py`） | 否 |
| `.packaging-work/` | 打包暂存目录 | 是（打包脚本自动重建，用完即清） |

## 标准工作流

所有改动先按 [docs/Git工作流规范.md](docs/Git工作流规范.md) 走 Issue → 分支 → 提交 → PR → Squash 合并 → 发布；
`main` 保持可发布，不直接提交或强推。以下为本地构建与验收命令：

1. **改引擎 / 宿主端**
   ```bash
   cd 工程区域/engine/apfelkern
   ninja -C build --target ikernel-stub   # 宿主机上的 stub（宿主界面为纯 Python 的 amd64_linmac26_py/，无需编译）
   python3 amd64_linmac26_py/build_resources.py  # 改过图标后重编 resources.rcc
   # 完整引擎（NDK ikernel/p0probe、Go fwprep、会话）用：
   bash ../../../工具链和资源文件必存档/构建与打包/一键构建.sh
   ```
2. **改 GPU 栈（需要重建 gpu-host 时）**：使用 `工具链和资源文件必存档/工具链/` 里的离线
   Rust 工具链，从 `.gpu-work/src` 构建，产物复制到 `engine/gpu-host/bin/` 并去调试符号。
3. **打包**（只产出一个主程序 DEB + 独立系统包文件，落到用户指定目录）
   ```bash
   python3 工具链和资源文件必存档/构建与打包/build_deb.py
   # → 产物作品储存与交付/软件包/amd64-linmac26_<版本>_amd64.deb
   # → 产物作品储存与交付/系统包/InstallAssistant.pkg（硬链接，不重复占盘）
   ```
4. **验收**（无 root 依赖；含从交付 DEB 实际启动 macOS 26 的实测）
   ```bash
   python3 工程区域/tests/verify_release.py
   # 报告：工程区域/tests/release-test-report.json
   python3 工程区域/tests/check_hygiene.py   # 开源规范与仓库卫生（验收脚本已内置调用）
   python3 -B 工程区域/tests/l2_acceptance.py  # L2 无固件验收（需 PySide6 与已构建 ikernel-stub）
   ```
5. **文档**：发行说明、使用说明写入 `docs/`；交付目录里只放包与 `SHA256SUMS`，不放说明文件。

## 工作区纪律

- 首方源文件必须带 `SPDX-License-Identifier`（`tools/fwprep/aea/` 为 MIT，其余 GPL-3.0-or-later）；`check_hygiene.py` 会检查。
- 测试临时目录统一用 `工程区域/.il-verify-*` / `.il-live-*` 前缀，结束后用系统 `rm` 直接删除
  （不要走桌面回收站：大目录删除会被安全删除保护拦截并中断脚本）。
- 调试期的一次性转储（`.bin` / `.dis` / `.text` / `.syms` / 临时日志截图）不要留在工程目录里；
  有价值的结论写进 `docs/`。
- 不在用户家目录或 `/tmp` 遗留不明垃圾；发布目录只放当前交付文件，历史包由用户自行保留。
