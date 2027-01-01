# AMD64 Linmac26 PySide6 宿主界面（`amd64_linmac26_py/`）

AMD64 Linmac26 的宿主窗口、首次设置向导、设置对话框与 macOS 屏幕显示，统一使用 **Qt 官方
PySide6 + Qt Widgets + Fusion** 实现。整套外观由应用自己掌控：一份固定 `QPalette`、一份
全局 QSS、一套打进 Qt 资源的 SVG 图标和全布局管理器排版；不依赖桌面环境主题，在各 Linux
发行版上呈现同一套界面。本目录自 v00.11 起是 DEB 的默认入口（`/usr/bin/amd64-linmac26` 启动脚本
加载 `/usr/lib/amd64-linmac26/amd64_linmac26_py/`）；旧 C++ 宿主（`../ilinuxamd/`、`../shell/`）保留为
默认不构建的参考实现（CMake 选项默认 OFF）。

## 设计约定（改界面只改这几处）

| 关注点 | 位置 | 约定 |
| --- | --- | --- |
| 颜色、圆角、间距、控件外观 | `theme.py` | `DARK` / `LIGHT` 两套完整色板；`QSS` 是唯一全局样式表；`apply_theme()` 设定 `Fusion` 风格、固定 `QPalette` 与 QSS。页面里不要散写 `setStyleSheet`。 |
| 图标 | `assets/icons/*.svg` | 线稿统一白色（`stroke="#ffffff"`），运行时由 `icons.icon(name)` 按当前主题文字色调色；`logo.svg`、勾选/下拉箭头直接使用。 |
| 资源打包 | `resources.qrc` → `resources.rcc` | SVG 加入 qrc 后用 `python3 build_resources.py`（调用 `pyside6-rcc` 或 `/usr/lib/qt6/libexec/rcc -binary`）重新编译；启动时 `QResource.registerResource` 注册。 |
| 布局 | 各页面模块 | 只用 `QVBoxLayout` / `QHBoxLayout` / `QGridLayout` / `QStackedWidget`，不写死控件坐标。 |
| 通用控件 | `widgets.py` | `Card`（圆角卡片）、`Row`（设置行）、`ScrollPage`（可滚动页面）、`button/label/badge`。 |
| 配置 | `config.py` | 读写 `~/.config/amd64-linmac26/standard.conf`，节/键与 C++ 宿主一致。 |

## 模块地图

| 文件 | 职责 |
| --- | --- |
| `app.py` / `__main__.py` | 入口与命令行，兼容 C++ 宿主的全部测试/诊断选项（`--edition-info`、`--network-check`、`--no-start`、`--guide-step`、`--open-settings`、`--settings-page`、`--grab`、`--grab-delay`、`--shot`、`--quit-after`、`--root`、`--panel`、`--port`、`--kernel`、`--libexec`、`--stub-demo`）。 |
| `main_window.py` | 主窗口：主页（启动/设置/向导入口与状态）、屏幕页（画面 + 顶部控制拉柄）、生命周期与窗口自适应。 |
| `panel_link.py` | `IDFB/IDPW` 面板链路（Python socket + `QtCore.QSocketNotifier`，不依赖 QtNetwork）与 `ScreenView`（保持宽高比绘制、指针/键盘/滚轮注入、焦点离开释放按键）。 |
| `engine.py` | 查找 `ikernel` / `gpu-host` 并启动：独立进程组、`@amd64-linmac26-gpu-<pid>` 抽象套接字、日志写入 `<data>/logs/kernel-boot.log`；停止/内核退出后按 `/proc/<pid>/exe` 清理各自 `setsid()` 的访客子进程（启动前只清孤儿，不误杀并行实例）。 |
| `setup_guide.py` | 首次设置向导 6 步：欢迎 → 设备检查 → 图形（GPU 开关）→ 后台运行 → macOS 26 固件（导入/下载/校验/准备系统，带进度）→ 首次启动。 |
| `settings_dialog.py` | 设置对话框 9 页（含侧栏搜索过滤）：设备、显示与图形、导航与输入、应用与文件、存储与数据、语言、硬件与权限、反馈与诊断、关于与更新。 |
| `system_components.py` | 准备根辅助：`ensure_gpu_bundle`（复制访客 Metal 插件到 `Library/GPUBundles` 并写 `user.com.apple.rootless` xattr）、`ensure_app_components`（App cryptex 补全、Applications 模板、`fwprep intel -fix/-dock/-launchd`）、`apply_guest_locale`（写入中英文 `GlobalPreferences`）。 |
| `firmware.py` | macOS 26.7.3（25G342）安装包常量、大小与 SHA-256 校验、`ImportThread` 导入、`DownloadThread` 在线下载（`fetch_script()` 优先取包内 `scripts/fetch_pkg.py`，其次源码树 `工程区域/scripts/fetch_pkg.py`，多连接续传后校验）。 |
| `clipboard_share.py` | 通过访客 `Library/Caches/Apfelkern` 的 `to-guest`/`to-host` 文件同步文本剪贴板（与访客会话剪贴板循环对应）。 |
| `network_check.py` | 接口 / DNS / HTTPS 诊断（`ip`、`socket.getaddrinfo`、`curl`），输出格式与 C++ 版一致。 |
| `edition.py` | 版本、产品标识、默认路径与中英文文案助手 `tr()`。 |
| `build_resources.py` | 把 `resources.qrc` 编译为 `resources.rcc`。 |

## 运行与验证（开发）

依赖：Python 3 + PySide6（`QtCore`、`QtGui`、`QtWidgets` 三个模块即可；SVG 使用系统 Qt 的
`libqsvg` 图标插件）。Debian 可用 `python3-pyside6.qtcore/qtgui/qtwidgets` 分包，或
`pip install PySide6`（自带 Qt 库与 SVG 插件）。

```bash
cd 工程区域/engine/apfelkern

# 主页（带可用系统根时进入“已就绪”）
XDG_CONFIG_HOME=/tmp/il-cfg XDG_DATA_HOME=/tmp/il-data \
  python3 -m amd64_linmac26_py --no-start --root ~/.local/share/amd64-linmac26/system/root

# 无头截图自检（与 verify_release.py 相同的调用方式）
QT_QPA_PLATFORM=offscreen python3 -m amd64_linmac26_py --no-start --guide-step 4 \
  --grab /tmp/guide4.png --grab-delay 800
QT_QPA_PLATFORM=offscreen python3 -m amd64_linmac26_py --open-settings --settings-page storage \
  --grab /tmp/storage.png --grab-delay 1200

# 诊断命令
python3 -m amd64_linmac26_py --edition-info
python3 -m amd64_linmac26_py --network-check
```

## 已实现与待对齐

已实现（v00.11 默认宿主）：外观主题系统（深/浅）、主页、设置 9 页（含搜索过滤）、设置向导 6 步、
面板链路与画面显示、指针/键盘/滚轮/触摸注入、内核与 gpu-host 启动/停止/重启（退出清理访客子进程）、
标准配置文件兼容、网络诊断、命令行契约、qrc 图标、在线固件下载（多连接续传）与 SHA-256 校验、
本地固件导入、首次准备流程（`fwprep intel -root … -session … <pkg>`，解析 `step`/`progress` 并显示
阶段与进度）、GPU bundle 同步与 rootless xattr、App cryptex/Applications 补全与
`fwprep -fix/-dock/-launchd`、访客语言写入、文本剪贴板共享、共享文件夹挂载参数
（`--share <dir> /Users/darwin/Desktop/Shared`）、拖入文件到画面（`.dmg/.xip` 调
`fwprep app -root <root> <image>` 安装，失败或其他文件复制到访客桌面并自动避让重名）。

构建与打包：`一键构建.sh` 第 1 步只构建 `ikernel-stub` 并重编 `resources.rcc`；`build_deb.py`
把本目录复制到 `/usr/lib/amd64-linmac26/amd64_linmac26_py/`（另携带 `scripts/fetch_pkg.py`），写入
`/usr/bin/amd64-linmac26` 启动脚本（设置 `AMD64_LINMAC26_LIBEXEC`/`AMD64_LINMAC26_GPU_BUNDLE`/`PYTHONPATH` 后
`exec python3 -m amd64_linmac26_py`），并在 `Depends` 声明 `python3-pyside6.qtcore/qtgui/qtwidgets (>= 6.4)`、
`qt6-svg-plugins`、`qt6-wayland`。`verify_release.py` 从交付 DEB 验证入口脚本、界面包、截图、
真实启动与退出无残留（21 项）。
