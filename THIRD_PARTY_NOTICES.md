# 第三方组件与许可声明（THIRD_PARTY_NOTICES）

AMD64 Linmac26 自身以 **GPL-3.0-or-later** 发布（全文见根目录 [LICENSE](LICENSE)）。本文件列出随项目
源码或交付包一起分发的第三方组件、其许可证与文本位置。

## 1. 随交付包分发的组件

| 组件 | 用途 | 许可证（SPDX） | 许可证文本位置 |
| --- | --- | --- | --- |
| Apfelkern / iDroid `ikernel` 及其内核、fwprep、会话程序衍生部分 | 引擎与固件准备 | `GPL-3.0-or-later` | 根目录 `LICENSE` |
| reims-vgpu（`gpu-host` 与 `reims-graphics.bundle`） | 虚拟 GPU 宿主与访客 Metal 插件 | `GPL-2.0-or-later OR LGPL-3.0-or-later`（本项目按 LGPL-3.0-or-later 使用） | `工程区域/engine/gpu-host/licenses/reims-vgpu-LICENSE`、`LICENSE-LGPL-3.0`；包内 `/usr/share/doc/amd64-linmac26/third-party/` |
| metal2vulkan（`gpu-host` 内嵌运行时） | 访客 Metal 到 Vulkan 的翻译与运行时 | `GPL-2.0-or-later OR LGPL-3.0-or-later` | `工程区域/engine/gpu-host/licenses/metal2vulkan-LICENSE`、`LICENSE-LGPL-3.0`；包内 `/usr/share/doc/amd64-linmac26/third-party/` |
| Qt 6（Core/Gui/Widgets/Network/DBus） | 宿主图形界面 | `LGPL-3.0`（系统动态库，不随包静态分发） | 由发行版包提供（`libqt6core6t64` 等） |
| Mesa Vulkan 驱动（`mesa-vulkan-drivers`） | 宿主 Vulkan 设备 | 由发行版提供（MIT 等） | 系统包，不随本项目分发 |
| `tools/fwprep/aea/` | 固件 AEA 解密读取（取自 `blacktop/ipsw` v3.1.758） | `MIT` | `工程区域/engine/apfelkern/tools/fwprep/aea/LICENSE` |

`reims-vgpu` 与 `metal2vulkan` 的双许可中，GPL-2.0 全文可在各上游仓库 `LICENSE-GPL-2.0` /
`LICENSES/GPL-2.0-or-later.txt` 获取；本项目选择 LGPL-3.0-or-later 路径，其权限附于 GPL-3.0
（根目录 `LICENSE`），LGPL-3.0 全文见 `工程区域/engine/gpu-host/licenses/LICENSE-LGPL-3.0`。

## 2. 不随仓库或交付包分发的组件

- **macOS 系统包 `InstallAssistant.pkg`**：Apple 的软件，本项目不拥有也不分发其权利；用户从
  Apple 获取或自行提供，仅可在符合 Apple 许可的范围内使用（Apple 软件许可通常限定于
  Apple 品牌硬件）。本仓库的检查脚本只校验用户本地文件的哈希，不包含其内容。
- **Archived 工具链**（`工具链和资源文件必存档/工具链/`：Go、Android NDK、lld、Rust 工具链、
  cargo 缓存等）仅作为离线构建环境存档，不属于交付应用包；各自保留上游许可证（Go BSD-3-Clause、
  Android NDK Apache-2.0 及 LLVM Apache-2.0 with LLVM-exception、Rust MIT/Apache-2.0 等）。
- **上游参考资料**（`源代码资产/`）：iDroid / Apfelkern 等原始资料，只读参考，归属各自作者。

## 3. 上游来源

- iDroid：<https://github.com/tiann/iDroid>
- Apfelkern：iDroid 的 x86_64 桌面分叉（本仓库 `工程区域/engine/apfelkern` 为其扩展分叉）
- reims-vgpu：<https://github.com/steelbrain/reims-vgpu>
- metal2vulkan：<https://github.com/steelbrain/metal2vulkan>
- blacktop/ipsw（`aea` 包）：<https://github.com/blacktop/ipsw>

## 4. 商标与免责声明

macOS、Safari、Finder、Apple 及相关标识是 Apple Inc. 的商标。本项目与 Apple 无关联、未获其
认可或赞助。所有第三方名称仅用于说明兼容性与来源。软件按 GPL 等许可“按现状”提供，不含任何
明示或默示担保。
