## 关联 Issue

Closes #

## 变更摘要

（做了什么、为什么、影响范围。）

## 修复判类（修复类 PR 必填）

依据 `工程区域/docs/根因收口与契约化方案.md` 第 1 节；非修复类 PR 填“不适用”。

- 判类（根因修复 / 单点适配 / 不适用）：
- 类登记号：
- 同类清点：
- 回归用例（仓库内可重放）：

## 验证

- [ ] 轻量 CI 通过（`check_hygiene.py` / `fwprep` Go 测试与 `gofmt` / 脚本语法）
- [ ] `python3 工程区域/tests/check_hygiene.py`
- [ ] `python3 工程区域/tests/verify_release.py`（或说明为何不适用）
- [ ] 涉及引擎/访客：`scripts/test-root.sh`（21 项）与 `scripts/test-guest.sh`（8 项）
- [ ] 涉及显示/GPU/输入/固件准备：真实桌面复核，并附实测数据（帧率、日志、截图）

## 合规确认

- [ ] 本次变更不含 Apple 固件、`InstallAssistant.pkg`、解包系统根、共享缓存、plist、设备树或访问令牌
- [ ] 新增首方源文件带 `SPDX-License-Identifier: GPL-3.0-or-later`（`tools/fwprep/aea/` 为 MIT）
- [ ] 已同步版本号与文档（如适用）：`Edition.h`、`build_deb.py`、`verify_release.py`、
      `版本路线与已知限制.md`、`检验报告-vXX.XX.md`、`开发历程.md`

## 已知限制与后续项

（未解决项、后续任务或风险说明。）
