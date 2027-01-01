# 参与 AMD64 Linmac26 开发（CONTRIBUTING）

感谢你愿意参与。本文件说明开发环境、代码规范、测试要求和提交流程；项目目标、目录纪律与
红线以根目录 [AGENTS.md](AGENTS.md) 为准。

## 1. 开始之前

- **先读文档**：[README.md](README.md)、[AGENTS.md](AGENTS.md)、
  [工程区域/README.md](工程区域/README.md)、
  [工程区域/docs/架构说明.md](工程区域/docs/架构说明.md)。
- **不要提交 Apple 内容**：固件、`InstallAssistant.pkg`、系统根、共享缓存、plist 与设备树
  一律不得进入仓库、补丁或测试夹具。`源代码资产/` 只读参考，不修改、不在其中构建。
- **Clean-room**：可以阅读 Apple 公开文档/开源代码理解行为，但不复制 APSL 代码；接口名、
  调用号与结构体布局需在文件注释中注明来源。
- **红线操作需先与维护者确认**：安装系统软件（`sudo`/`apt`）、修改系统配置或环境变量、
  删除用户文件、改变产品路线或版本规则、公开发布含 Apple 固件的包。

## 2. 开发环境与构建

所有工具链都已归档在 `工具链和资源文件必存档/`，构建无需 root、可离线复现：

- Go 1.26.5（`工具链/go`）：构建 `fwprep`
- Android NDK r27c（`工具链/android-ndk-r27c`）：构建 `ikernel` 与 `p0probe`
- CMake + Ninja + C++20 编译器：构建 `ikernel-stub`（宿主界面 `amd64_linmac26_py/` 为纯 Python，无需 Qt 开发包）
- `工具链/lld/ld64.lld` 与 `clang`：构建访客会话程序 `apfelkern-session`
- 离线 Rust 工具链与 cargo 缓存：重建 `gpu-host` 时使用（见上游台账）

常用命令：

```bash
# 一键编译 + 打包 + 验收（交付目录只保留当前版本文件）
bash 工具链和资源文件必存档/构建与打包/一键构建.sh --verify

# 仅编译（引擎、内核、fwprep、会话程序）
bash 工具链和资源文件必存档/构建与打包/一键构建.sh

# 增量编译 ikernel-stub（宿主界面无需编译）
cd 工程区域/engine/apfelkern && cmake --build build --target ikernel-stub

# 仅重建内核
ninja -C 工程区域/engine/apfelkern/build/kernel

# 验收与测试
python3 工程区域/tests/verify_release.py      # 交付与实机启动验收（含真实 macOS 26 启动）
python3 工程区域/tests/check_hygiene.py       # 许可证头、必需文档、仓库卫生
sh 工程区域/engine/apfelkern/scripts/test-root.sh <系统根>
sh 工程区域/engine/apfelkern/scripts/test-guest.sh
```

测试临时目录必须使用 `.il-verify-*` / `.il-live-*` 前缀并在结束时用系统 `rm` 删除；不要在
家目录或 `/tmp` 遗留脚本、日志或转储。

## 3. 代码规范

### 通用

- **许可证头**：每个首方源文件第 2 行（`#!` 之后）写 `SPDX-License-Identifier: GPL-3.0-or-later`；
  `tools/fwprep/aea/` 下沿用上游 MIT。`check_hygiene.py` 会检查。
- **语言**：引擎与宿主源码注释用英文；面向用户的文案、发行/使用说明与产品文档用中文。
- **注释只写事实**：技术事实、不变量与取舍原因；不写改动过程、时间线、情绪、评价与推测，
  不使用第一人称。
- **小步提交**：一个提交解决一件事，提交信息说明动机与验证方式；不要混入无关格式化。

### C++ / Qt（宿主与内核）

- 默认宿主是 `amd64_linmac26_py/` 的 PySide6 界面（规范见下一小节）；旧 C++ 宿主（`ilinuxamd/`、
  `shell/`）为默认不构建的参考实现（CMake 选项 `BUILD_ILINUXAMD`/`BUILD_LEGACY_APFELKERN`
  默认 OFF），修改它时保持可编译、API 不高于 Qt 6.4（必要时用 `#if QT_VERSION`）。
- 内核位于 `kernel/`，直接与 iDroid 上游同构：新增 x86_64 代码优先放新文件
  （`kernel/arch/x86_64/` 等）；修改来自 iDroid 的文件要小，并用 `Apfelkern:` 开头注释说明。
- 端口/协议保持兼容：面板链路（`kernel/hostlink.cpp`、`IDFB/IDPR/IDKY/...`）与
  `kernel/gpu_link.h` 只能追加，不改变既有格式语义。
- 编译新增代码零告警；不要留下调试日志（调试输出用 `--log missing,frames,...` 掩码门控）。

### PySide6 宿主界面（`amd64_linmac26_py/`，默认宿主）

- **外观只改一处**：配色、圆角、QSS 与固定 `QPalette` 集中在 `amd64_linmac26_py/theme.py`；页面里不要散写
  `setStyleSheet`，统一使用 `widgets.py` 的 `Card`/`Row`/`ScrollPage`/`button` 等控件。
- **布局**：只用 `QVBoxLayout`/`QHBoxLayout`/`QGridLayout`/`QStackedWidget`，不要用绝对坐标或
  `setGeometry` 摆放控件。
- **图标**：`assets/icons/*.svg`（白色线稿，运行时按主题着色）加入 `resources.qrc` 后执行
  `python3 工程区域/engine/apfelkern/amd64_linmac26_py/build_resources.py` 重新生成 `resources.rcc`；
  代码里用 `icons.icon("name")` 取图标。
- **运行**：`cd 工程区域/engine/apfelkern && python3 -m amd64_linmac26_py --no-start`；仅依赖 PySide6 的
  QtCore/QtGui/QtWidgets 与 Qt 的 SVG 插件，不依赖 QtNetwork。
- **命令行契约**与旧 C++ `main.cpp` 保持兼容（`--edition-info`、`--network-check`、`--no-start`、
  `--guide-step N`、`--open-settings --settings-page PAGE`、`--grab FILE --grab-delay MS`、
  `--shot FILE@SEC`、`--quit-after SEC`），新增或调整参数时同步 `ilinuxamd/main.cpp` 与
  `verify_release.py`。
- **打包**：`build_deb.py` 把本目录安装到 `/usr/lib/amd64-linmac26/amd64_linmac26_py/`（并随包携带
  `scripts/fetch_pkg.py`）、生成 `/usr/bin/amd64-linmac26` 启动脚本；新增运行依赖时同步更新
  `PY_RUNTIME_DEPENDS` 与《兼容性矩阵.md》。

### Go（`tools/fwprep/`）

- 运行 `gofmt -w tools/fwprep` 保持格式；`go test ./...` 须通过（如本机有测试）。
- `fwprep` 是唯一准备/修复固件根的工具，不要在别处写第二个改根脚本。
- `-fix`（每次启动执行）必须幂等，并在清理 launchd 后重新应用 Intel 会话替换。

### Python / Shell（测试、打包与辅助脚本）

- 仅用标准库；脚本入口带职责清晰的模块 docstring。
- 打包脚本 `build_deb.py` 必须按二进制真实符号声明依赖下限，不得钉死构建机版本；
  交付目录只允许当前 `amd64-linmac26_<版本>_amd64.deb`、`InstallAssistant.pkg` 与 `SHA256SUMS`。
- 删除大目录使用 `/usr/bin/rm`，避免桌面安全删除拦截。
- 仿真边界账本：`工程区域/docs/sim-ledger.json` 由 `python3 工程区域/tests/export_sim_ledger.py` 从
  `kernel/*.cpp` 的 `ILOG(kMissing, ...)` 与 `NOTE_TOLERANT(...)` 机械导出；新增宽容路径必须带账本条目
  （改完源码后重跑导出脚本，`--check` 可校验是否过期）。

## 4. 版本规则与文档同步

- 版本号 `XX.XX`：整数位用于大功能/架构升级，小数位用于修复、优化与微调。
- 每次版本变更需同步（门禁第 3 项核对其中前 6 处版本载体：`Edition.h`、`edition.py`、
  `build_deb.py`、`verify_release.py`、`SECURITY.md`、`README.md`）：
  1. `工程区域/engine/apfelkern/ilinuxamd/Edition.h`（`ILINUXAMD_VERSION`）
  2. `工程区域/engine/apfelkern/amd64_linmac26_py/edition.py`（`VERSION`）
  3. `工具链和资源文件必存档/构建与打包/build_deb.py`（`VERSION`、changelog、RELEASE_NOTES、USAGE）
  4. `工程区域/tests/verify_release.py`（`APP_VERSION` 与文案）
  5. `SECURITY.md`（“当前受支持版本”）
  6. `README.md`（“当前版本”）
  7. `工程区域/docs/版本路线与已知限制.md`（新版本章节，事实与实测数据）
  8. `工程区域/docs/检验报告-vXX.XX.md`（验收结果与证据）
- 发行说明、使用说明由 `build_deb.py` 生成到 `工程区域/docs/`，不要手改生成结果后忘记源头。
- 涉及上游组件变更时，更新 `工程区域/docs/组件版本与上游更新.md`；涉及 iDroid 能力对照时更新
  `工程区域/docs/iDroid对齐记录.md`。

## 5. 测试与验收要求

### 测试分层

| 层 | 需要什么 | 怎么跑 |
| --- | --- | --- |
| 纯 Python 单测 | 无（不需要 PySide6、固件或真实根） | `python3 -B -m unittest discover -s 工程区域/tests -p 'test_*.py' -v`（CI 运行；覆盖 `config.py`、`edition.py` 等不依赖 Qt 的模块） |
| Qt 宿主单测 | PySide6 + `QT_QPA_PLATFORM=offscreen` | `panel_link.py`、`engine.py` 等顶层 import PySide6 的模块，归 L2 本地脚本或后续 Qt job（v00.12 起在 CONTRIBUTING 此处登记） |
| L2 无固件验收 | PySide6 + 已构建的 `ikernel-stub`（`工程区域/engine/apfelkern/build/bin/ikernel-stub`，或 `--stub PATH`）；无 Apple 固件、无真实根 | `python3 -B 工程区域/tests/l2_acceptance.py`（20 条检查 + 负向对照；`--corrupt panel-magic|conf-key` 应非零退出；CI 第三 job 按《软件工程方向》§4.3 在 v00.14 再定） |
| L3 有固件/真实根 | `InstallAssistant.pkg`、已准备系统根、真实桌面 | `python3 工程区域/tests/verify_release.py`、`sh scripts/test-root.sh <系统根>`、`sh scripts/test-guest.sh` |

提交前至少运行：

```bash
python3 工程区域/tests/check_hygiene.py
python3 -B -m unittest discover -s 工程区域/tests -p 'test_*.py' -v
python3 工程区域/tests/verify_release.py
cd 工程区域/engine/apfelkern
sh scripts/test-guest.sh
sh scripts/test-root.sh <系统根路径>
```

修改显示、GPU、输入或固件准备逻辑时，还需在真实桌面会话复核并在检验报告记录命令、环境与
实测数据（帧率、日志行、截图）；没有实测的结论不得写成已验证。

## 6. 提交与 Pull Request

- 工作流（Issue → 分支 → 提交 → PR → Squash 合并 → 发布）、标签与里程碑约定见
  [工程区域/docs/Git工作流规范.md](工程区域/docs/Git工作流规范.md)；`main` 保持可发布，不直接提交或强推。
- 分支从最新 `origin/main` 创建，命名 `<type>/<issue>-<slug>`（`feat/`、`fix/`、`refactor/`、`docs/`、
  `test/`、`chore/`，如 `fix/12-mobileassetd-prune`）；一个 PR 只做一件事，合并后删除分支。
- 提交信息用祈使句说明“做了什么与为什么”，如 `kernel: write the framebuffer VBL fields at
  the panel refresh rate`；正文关联 Issue（`Closes #N` / `Refs #N`）并写明验证方式。
- PR 标题沿用提交主题；正文按 `.github/pull_request_template.md` 填写，包含变更摘要、验证命令与
  结果、已知限制或后续项，并用 `Closes #N` 关联 Issue；涉及 UI 时附实际运行截图。
- 修复类 PR 须按《工程区域/docs/根因收口与契约化方案.md》第 1 节写明判类、同类清点与回归用例，
  并给出类登记号。
- 合并前须通过轻量 CI（`check_hygiene.py`、`fwprep` Go 测试与脚本语法检查）；`verify_release.py`、
  `scripts/test-root.sh`、`scripts/test-guest.sh` 与真实桌面复核按第 5 节在本地执行并在 PR 记录证据；
  合并使用 Squash and merge。
- 不要在 PR 中包含生成物（`build/`、`work/`、`__pycache__`、临时日志、打包暂存）。
- 贡献按 GPL-3.0-or-later 授权（`tools/fwprep/aea/` 的 MIT 部分保留原许可）。

## 7. 报告问题

请附：AMD64 Linmac26 版本（设置 → 关于 或 `amd64-linmac26 --edition-info`）、Linux 发行版与内核、
GPU 与 Vulkan 驱动、复现步骤、内核/应用日志（设置 → 反馈与诊断 → 导出诊断报告，或
`amd64-linmac26 --network-check` 网络诊断输出），以及系统包 SHA-256。不要附包含 Apple 固件内容
的文件。
