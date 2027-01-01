# 安全策略（SECURITY）

## 支持范围

当前受支持版本为 **v00.12**（`amd64-linmac26 --edition-info` 可查版本与包名）。

范围包括本仓库与交付包中的组件：宿主 `amd64-linmac26`（PySide6 + Qt Widgets 界面、向导与设置）、`ikernel`、`fwprep`、
`apfelkern-session`、`gpu-host`（含 reims-vgpu 与 metal2vulkan 运行时）、访客图形插件
`reims-graphics.bundle`，以及打包、构建与验收脚本。

Apple 的 macOS 26 系统组件（Safari、WindowServer 等）不属于本项目，相关问题请勿作为本项目漏洞上报。

## 报告漏洞

- 请使用仓库 **Security → Report a vulnerability**（私有漏洞报告）。
- 无法使用私有报告时，请通过维护者的私下渠道联系，不要先公开细节。
- 无论何种渠道，**不要**在报告或附件中包含 Apple 固件、`InstallAssistant.pkg`、解包系统根、plist、
  设备树或任何访问令牌。

报告请包含：版本（`amd64-linmac26 --edition-info`）、Linux 发行版与内核、GPU 与 Vulkan 驱动、复现步骤、
影响说明，以及必要的精简日志或崩溃输出。

## 处理方式

维护者会确认收到并进行评估；确认的问题在修复后随版本发布，并在 `工程区域/docs/开发历程.md` 与
发行说明中记录（不公开漏洞利用细节之前先与报告者协调）。修复发布前请勿公开细节。

## 数据与隐私

AMD64 Linmac26 在本地运行，不收集遥测、不上传用户数据。`amd64-linmac26 --network-check` 会主动进行 DNS 与
HTTPS 连通性检测；固件下载与系统包导入均在本地完成，系统包文件不会上传。
