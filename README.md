# AMD64 Linmac26

在普通 Linux 桌面窗口里**原生运行 x86_64 macOS 26 用户态**的 iDroid 风格发行版。
不是模拟器、不是网页桌面：引擎真实执行 macOS 26 的 x86_64 程序，通过 `ikernel`、`fwprep`、
`apfelkern-session` 与 PySide6（Qt Widgets）宿主窗口构成完整桌面，GPU 加速由 `gpu-host`（reims-vgpu + metal2vulkan）
提供。

- 产品名：**AMD64 Linmac26**（包名 `amd64-linmac26`，桌面/AppStream ID `org.amd64linmac26.App`）
- 当前版本：**v00.12**（见 `工程区域/docs/版本路线与已知限制.md`）
- 当前阶段：**第二阶段：开源合规与持续更新**（2027-01-01 起，见 `工程区域/docs/第二阶段规划.md` 与 `工程区域/docs/开发历程.md`）
- 交付形态：单一应用 DEB（约 20 MB）+ 独立的 macOS 系统包文件 `InstallAssistant.pkg`（约 18.4 GB）
- 许可证：GPL-3.0-or-later（详见 [LICENSE](LICENSE) 与 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)）

> 本项目不包含任何 Apple 固件、系统镜像或共享缓存。`InstallAssistant.pkg` 由用户自行从 Apple
> 获取或提供，仅限在符合 Apple 许可的范围内私用；仓库与发行包中只有引擎、前端与构建脚本。

## 功能概览

- **完整的 macOS 26 桌面**：菜单栏、程序坞（Dock）、访达、壁纸与 Liquid Glass 玻璃效果。
- **iDroid 全流程外壳**：首次设置向导（欢迎/设备检查/图形/后台运行/固件/首次启动）、
  统一 Qt Widgets（PySide6 + Fusion）界面、设置窗口（搜索、显示与图形、存储与数据、语言、反馈与诊断等）、Mac 控制栏。
- **固件两种获取方式**：从 Apple 在线下载（多连接、断点续传）或导入本地系统包文件
  （xdg-desktop-portal 文件选择器，核对大小与 SHA-256 后复制到应用数据目录）。
- **真实 Metal → Vulkan 图形栈**：访客内 Metal 应用经 `reims-graphics.bundle` 与 `gpu-host`
  在宿主 Vulkan 设备上合成与渲染（无 Vulkan 设备自动退回软件显示）。
- **交互**：单一宿主指针、键盘与 Command 键、共享剪贴板、共享文件夹、拖入文件与
  `.dmg/.xip` 安装应用。
- **显示**：宿主可设起始分辨率/刷新率（默认 120 Hz），访客“系统设置 → 显示器”可实时切换模式。
- **Safari**：可从 Dock 或 `/Applications/Safari.app` 启动并渲染包含 JavaScript 的网页。
- **用户与群组**：修改显示名与登录密码（ACM 上下文数据协议）。

已知限制（截至 v00.12）：暂未接入声音输出、Spotlight 搜索与摄像头；动态/航拍壁纸不可用
（其导出守护进程已禁用）；窗口拖动帧率受显示刷新率限制（120 Hz 刷新下 1600×1000 实测约
84–87 fps、1920×1200 约 82 fps；60 Hz 刷新下约 60 fps），偶发长帧尚未完全消除；macOS 内默认账户
`darwin`，钥匙串/管理员密码 `darwin`。详见
[工程区域/docs/版本路线与已知限制.md](工程区域/docs/版本路线与已知限制.md)。

## 架构总览

```
AMD64 Linmac26 宿主（PySide6 / Qt Widgets + Fusion，工程区域/engine/apfelkern/amd64_linmac26_py/）
  ├─ 向导 / 设置 / 窗口 / 屏幕链路（PanelLink） / 诊断
  ├─ 启动 fwprep：准备或修复 macOS 系统根（解包、缓存、会话与 launchd 修补）
  ├─ 启动 ikernel：x86_64 用户态内核（直接执行访客程序，解释 Mach/IPC/BSD/IOKit）
  │    ├─ apfelkern-session：顶替 loginwindow 打开图形会话
  │    └─ reims-graphics.bundle：访客 Metal 插件（随包安装）
  └─ 启动 gpu-host：reims-vgpu + metal2vulkan 的 GPU 后端，经 Vulkan 驱动使用宿主显卡
```

| 组件 | 源码位置 | 说明 |
| --- | --- | --- |
| 宿主前端 | `工程区域/engine/apfelkern/amd64_linmac26_py/` | PySide6 + Qt Widgets/Fusion 统一界面、向导、设置、面板客户端（旧 C++ 宿主 `ilinuxamd/`、`shell/` 为默认不构建的参考实现） |
| 内核 | `工程区域/engine/apfelkern/kernel/` | `ikernel`（NDK 静态 bionic x86_64）、MIG/IPC/IOKit/BSD/GPU 桥接 |
| 固件工具 | `工程区域/engine/apfelkern/tools/fwprep/` | Go 编写：固件解包、Intel 系统准备与 `-fix` 每次启动修复 |
| 会话程序 | `工程区域/engine/apfelkern/guest/session/` | 访客内 `apfelkern-session`（替代加密 loginwindow） |
| GPU 宿主 | `工程区域/engine/gpu-host/` | `gpu-host`、`reims-vgpu-compile` 与许可文本 |
| GPU 访客插件 | `工程区域/engine/gpu-bundle/` | `reims-graphics.bundle`（随 DEB 安装到 `/usr/lib/amd64-linmac26/gpu/`） |

完整数据流、协议与线程模型见
[工程区域/docs/架构说明.md](工程区域/docs/架构说明.md)。

## 快速开始

### 使用交付包

1. 双击 `产物作品储存与交付/软件包/amd64-linmac26_00.12_amd64.deb`，在系统软件安装器中安装或升级。
2. 从应用菜单打开 **AMD64 Linmac26**，在向导的“macOS 26 固件”页导入
   `产物作品储存与交付/系统包/InstallAssistant.pkg`（或选择“从 Apple 下载”）。
3. 点“开始准备 macOS 26”，完成后点“下一步 → 启动 macOS”。

首次准备约需 28 GB 可用空间（系统包 18.4 GB + 解包后系统约 27 GB）。兼容的发行版与依赖下限见
[工程区域/docs/兼容性矩阵.md](工程区域/docs/兼容性矩阵.md)。

### 从源码构建与验收

工具链已完整归档在 `工具链和资源文件必存档/`（Go 1.26.5、NDK r27c、lld、离线 Rust 工具链与
cargo 缓存等），无需联网即可重建：

```bash
# 编译 + 打包 + 完整验收（推荐）
bash 工具链和资源文件必存档/构建与打包/一键构建.sh --verify

# 仅编译引擎与宿主（快）
bash 工具链和资源文件必存档/构建与打包/一键构建.sh

# 单独运行验收与测试
python3 工程区域/tests/verify_release.py          # 交付与实机启动验收
python3 工程区域/tests/check_hygiene.py           # 开源规范与仓库卫生检查
python3 -B 工程区域/tests/l2_acceptance.py        # L2 无固件验收（需 PySide6 与已构建 ikernel-stub）
cd 工程区域/engine/apfelkern
sh scripts/test-root.sh "$HOME/.local/share/amd64-linmac26/system/root"   # 根文件系统行为（需已准备系统）
sh scripts/test-guest.sh                                                # 访客测试程序
```

详细开发约定、代码规范与提交流程见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 目录结构

| 路径 | 内容 |
| --- | --- |
| `工程区域/` | 唯一源代码存放处：引擎工作副本、宿主、GPU 发布件、测试与文档 |
| `工程区域/engine/apfelkern/` | 引擎与宿主（ikernel / fwprep / apfelkern-session / PySide6 宿主 `amd64_linmac26_py/`） |
| `工程区域/docs/` | 版本路线与已知限制、发行说明、使用说明、检验报告、兼容性矩阵、架构说明、上游台账 |
| `工程区域/tests/` | 发布验收脚本、仓库卫生检查与验收报告 |
| `工具链和资源文件必存档/` | 免 root 离线工具链、构建/打包脚本（`构建与打包/build_deb.py`、`一键构建.sh`）与品牌资源 |
| `产物作品储存与交付/` | 当前交付文件：`软件包/amd64-linmac26_<版本>_amd64.deb`、`系统包/InstallAssistant.pkg`、`SHA256SUMS` |
| `源代码资产/` | 上游原始参考资料（只读）：iDroid / Apfelkern 等 |
| `AGENTS.md` | 项目工程规范与协作守则（目标、目录纪律、红线、文档/注释规范） |

## 文档索引

- [工程区域/README.md](工程区域/README.md)：工程目录职责与标准工作流
- [工程区域/docs/架构说明.md](工程区域/docs/架构说明.md)：组件、协议、数据流与线程模型
- [工程区域/docs/版本路线与已知限制.md](工程区域/docs/版本路线与已知限制.md)：逐版本交付内容与限制
- [工程区域/docs/兼容性矩阵.md](工程区域/docs/兼容性矩阵.md)：发行版、依赖下限与硬件要求
- [工程区域/docs/组件版本与上游更新.md](工程区域/docs/组件版本与上游更新.md)：上游版本台账与升级记录
- [工程区域/docs/iDroid对齐记录.md](工程区域/docs/iDroid对齐记录.md)：与上游 iDroid 的能力对照
- [工程区域/docs/第二阶段规划.md](工程区域/docs/第二阶段规划.md)：第二阶段目标、开源合规要求、上游跟进与持续更新流程
- [工程区域/docs/开发历程.md](工程区域/docs/开发历程.md)：第二阶段起的进展与上游核对记录
- [工程区域/docs/根因收口与契约化方案.md](工程区域/docs/根因收口与契约化方案.md)：修复判类、根因结论、影响面与契约化整改/回归范围
- [工程区域/docs/工程意识与教训.md](工程区域/docs/工程意识与教训.md)：可长期引用的工程准则（根因优先、契约先于实现、验收口径、验证分层、单一来源与机器门禁）、已核实的教训台账，以及对外扩展四轴的现状缺口与待办
- [工程区域/docs/Git工作流规范.md](工程区域/docs/Git工作流规范.md)：以 Git 推进的规范（Issue → 分支 → 提交 → PR → Squash 合并 → 发布、标签与里程碑、轻量 CI）
- [工程区域/docs/软件工程方向.md](工程区域/docs/软件工程方向.md)：往后若干版本的工程路线与判断（工程判断与方向总纲、阶段路线与退出条件、质量与验收工程、协作治理、对外扩展与合规、风险与止损、需人类确认的决策）
- [SECURITY.md](SECURITY.md)：安全漏洞报告与隐私说明
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)：社区行为准则
- `工程区域/docs/发行说明-vXX.XX.md`、`使用说明-vXX.XX.txt`、`检验报告-vXX.XX.md`：各版本发行与验收记录

## 上游与致谢

- [iDroid](https://github.com/tiann/iDroid)：`ikernel` 与整体流程的源头（GPL-3.0-or-later）
- Apfelkern：iDroid 的 x86_64 桌面分叉，本项目引擎工作副本的直接基础
- [reims-vgpu](https://github.com/steelbrain/reims-vgpu)：虚拟 GPU 与访客图形插件
- [metal2vulkan](https://github.com/steelbrain/metal2vulkan)：Metal 到 Vulkan 的翻译与运行时
- Embercore、m1ga/apfelkern 等同类项目的公开思路（见上游台账）

第三方组件的许可证与完整文本位置见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 许可证与法律声明

- 本项目以 **GPL-3.0-or-later** 发布，全文见 [LICENSE](LICENSE)；各源文件头部的
  `SPDX-License-Identifier` 标明其许可（`tools/fwprep/aea/` 为 MIT）。
- `reims-vgpu` 与 `metal2vulkan` 为 `GPL-2.0-or-later OR LGPL-3.0-or-later` 双许可，完整文本随
  交付包安装到 `/usr/share/doc/amd64-linmac26/third-party/`，仓库内位于
  `工程区域/engine/gpu-host/licenses/`。
- macOS、Safari、Apple 等名称与商标归 Apple Inc. 所有；本项目与 Apple 无关联，不包含、不分发
  任何 Apple 固件或系统镜像。使用 `InstallAssistant.pkg` 须遵守你与 Apple 之间的许可条款。
- 提交贡献即表示同意按 GPL-3.0-or-later 许可你的贡献（inbound = outbound）。
