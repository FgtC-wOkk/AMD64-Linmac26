# iDroid 对齐记录（上游 v0.15.1 为基准）

> 目的：逐条比对上游 iDroid / Apfelkern 的能力与稳定性改动，标注本项目的实现状态与依据。
> 基准为 iDroid **v0.15.1**（2026-12-31）的发布说明与提交记录；状态以本仓库的实现与实测结果为准。前一基准 v0.14.1 的条目保留。

## 一、已对齐

| 上游条目（v0.14.1） | 本项目实现 | 依据 |
| --- | --- | --- |
| 首次设置向导：选系统 → 设备检查 → 解除限制/后台 → 下载固件或使用本机固件 → 准备固件 | 欢迎 / 设备检查 / 图形 / 后台运行 / macOS 26 固件 / 首次启动 六步，步骤编号沿用 iDroid 口径 | `工程区域/engine/apfelkern/ilinuxamd/SetupGuide.cpp` |
| 固件可“下载”或“使用用户提供的固件文件” | 固件页并列“从 Apple 下载”与“导入系统包文件…”，导入调起系统文件选择器，文件位置任意 | 同上 + `NativeFileDialog.cpp`（xdg-desktop-portal） |
| 设置 → 网络检查（要能区分 DNS 解析失败与连接失败） | 设置 → 反馈与诊断 →“网络诊断…”，分别报告网络接口、DNS、HTTPS 三项；另提供 `amd64-linmac26 --network-check` 命令行 | `NetworkCheck.cpp`；实测输出：DNS 通过、HTTPS 200 |
| 设置 → 反馈与诊断 → 分享日志（报障必须附日志） | “导出诊断报告…”扩充为：版本、界面语言、访客语言、GPU 加速开关、配置/数据/系统包路径、面板尺寸与端口、宿主 Qt 与 glibc 版本、完整内核日志 | `MacSettingsDialog.cpp` |
| 覆盖安装保留已安装系统与固件，无需重新下载 | DEB 只带约 21 MB 程序，`~/.local/share/amd64-linmac26/` 下的系统包与已准备系统不受升级影响 | 交付结构：`软件包/` + `系统包/` |
| 设置 → 显示与图形 → 图形加速相关选项 | 设置 → 显示与图形 →“GPU 加速（Metal 合成 / Liquid Glass）”开关，默认开启 | `HostConfig::gpu` + `HostWindow.cpp` |
| 设置 → 显示与图形 → GPU 驱动选择（Safe / No UBWC） | 渲染后端为宿主侧软件 Vulkan（reims-vgpu + metal2vulkan），不产生 UBWC 读写，因此不受该类问题影响；纯软件 Vulkan（llvmpipe / lavapipe）下玻璃背景可能异常，见已知限制 | `docs/兼容性矩阵.md`、已知限制 |
| 删除系统（释放已安装系统占用） | 设置 → 存储与数据 →“删除系统”，确认文案沿用上游语义：里面的应用和数据会一起删除，要再用需重新下载并准备固件 | `MacSettingsDialog.cpp` |
| 设置里区分“系统语言”与“宿主语言” | 新增独立“语言”分类：AMD64 Linmac26 界面语言 + macOS 语言偏好（写入系统与访客用户两个偏好域，已实测被 macOS 接受并回写为二进制偏好） | `GuestLocale.cpp` |

| 桌面 Dock 默认入口（Apps / Safari） | `fwprep intel -fix` 写入 Dock 的 Apps 与 Safari 图块；Safari 可从 Dock 图标或 `/Applications/Safari.app` 启动并渲染网页与 JavaScript（v00.07 修复） | `tools/fwprep/macos.go` `addDefaultDockTiles`；`kernel/memobj.cpp`、`kernel/vm.cpp`、`kernel/bsd.cpp` |
| 显示模式（系统设置 → 显示器） | 内核显示模式表生成多组模式供访客切换，宿主设置支持起始分辨率与刷新率；v00.08 在真实桌面经 CoreGraphics 实测 1440×900 ↔ 1280×800 实时切换（set/restore 返回 0，内核日志记录显示模式切换） | `kernel/display_modes.h`、`kernel/iokit.cpp`；`检验报告-v00.08.md` |
| 显示刷新率与帧节拍（v0.15.x 刷新率跟踪相关 PR #2612/#5644 的思路） | v00.08 内核按 `--refresh`（宿主默认 120 Hz）写 StdFBShmem_t 的 vblTime/vblDelta/vblCount，WindowServer 不再回退 30 Hz；快速指针更新实测 100.1 fps，窗口拖动 44–45 fps（待继续优化）。上游 ADPF `'IDRR'` 实时刷新率协议用于 Android 端，macOS 侧无对应接口，仅吸收“显示节拍按面板刷新率驱动”的方向 | `kernel/iokit.cpp` `fb_watch`；`检验报告-v00.08.md` |
| 守护进程崩溃弹窗（wallpaperexportd） | v00.08 fwprep 禁用 `com.apple.wallpaper.export`，清理后重新应用会话替换；实测无该崩溃与弹窗 | `tools/fwprep/macos.go`、`tools/fwprep/intel_session.go` |
| 用户与群组改名/改密码授权 | 数据卷修复（登录窗口偏好、输入法、非安全令牌）+ ACM 上下文数据协议（0x28/0x29 按线格式存取，时间戳 8 字节）；实测修改显示名与登录密码均通过授权并持久化 | `tools/fwprep/macos.go`、`kernel/iokit.cpp` |

## 二、部分对齐（写入了偏好，但界面语言不由偏好决定）

- **客体系统语言**：`AppleLanguages` / `AppleLocale` 可写入全局域与 `darwin` 用户域，macOS 接受该
  写入并回写为二进制偏好；但 macOS 26 的**界面语言**由安装/首次设置阶段的选择决定，实测改写偏好后
  菜单栏仍为中文。上游 iDroid 通过新版 `fwprep locale` 写入更多文件实现切换（该实现面向 iOS，macOS
  需单独适配）。设置页对这一限制作了说明，并指向访客的系统设置。

## 三、已知限制（上游同样存在或本项目尚未覆盖）

- **玻璃背景变黑**：上游在“不支持 null descriptor 的 GPU”上出现；本项目走宿主 Vulkan，真实 GPU
  正常，使用 llvmpipe / lavapipe 等纯软件 Vulkan 时可能出现同类现象（需改用真实驱动）。
- **闲置后画面停止刷新**：上游修复了 iOS 闲置约 4 分钟后停止刷新的问题；访客画面由宿主进程驱动，
  长时间闲置后的刷新行为尚未专项回归（内核侧待办）。
- **键盘输入无对应按键的字符时整段被拒**：属访客系统自身行为（上游同款限制），内核语义未作改动。
- **macOS 系统设置 → 储存空间停在 “Loading items…”**：上游 v0.14.1 已修复该实验功能的问题；本项目
  使用上游引擎的 macOS 实验路径，未单独适配。
- **音频输出 / 摄像头 / Spotlight**：尚未接入。上游 iDroid 有对应的链接类功能，其 iOS 侧实现与本项目
  的 macOS 目标不同，需要另行设计桥接。

## 四、后续跟进方向

1. 移植/适配 `fwprep locale` 到 macOS 语义，实现真正的访客界面语言切换。
2. 音频输出桥接（上游有 `AudioLink` / `AudioOutput`），为当前最大的功能缺口。
3. 访客闲置后的画面刷新回归测试（对标上游 #5853）。
4. 显示层：自动适配小屏、HiDPI 与 Wayland/X11 差异；窗口拖动帧率从 44–45 fps 提升到 80–120 fps（参考 Embercore 的零拷贝显示与多缓冲快照）。
5. 跨发行版实测（Debian 12 / Ubuntu 24.04），把 Qt 6.4 下限从推断变为实测。
6. 评估上游 iDroid v0.15.x 的性能浮层（#788）与刷新率策略在宿主的呈现方式。
