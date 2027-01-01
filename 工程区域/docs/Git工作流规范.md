# AMD64 Linmac26 Git 工作流规范

> 适用范围：仓库 `AMD64-Linmac26`（GitHub：<https://github.com/FgtC-wOkk/AMD64-Linmac26>）的维护者、贡献者与各类编码代理/团队。
> 产品目标、目录纪律与红线以根目录 [AGENTS.md](../../AGENTS.md) 为准；代码与验收规范见
> [CONTRIBUTING.md](../../CONTRIBUTING.md)；修复判类依据
> [根因收口与契约化方案.md](根因收口与契约化方案.md) 第 1 节。本规范自 2027-01-01 起生效。

## 1. 硬规则

1. `main` 始终保持可构建、可发布；禁止直接向 `main` 提交、强推或绕过 PR 合并。
2. 一切改动按 **Issue → 分支 → 提交 → PR → 合并 → 发布** 推进；一个 PR 只解决一件事，并在正文用
   `Closes #N` 关联 Issue（文档、治理或紧急小修可当场补 Issue，但合并前必须有关联）。
3. 不得在仓库、分支、Issue、PR、日志或提交信息中写入访问令牌、Apple 固件、`InstallAssistant.pkg`、
   解包系统根、共享缓存、plist、设备树或其他受限内容。
4. 合并保持线性历史：PR 使用 **Squash and merge**，合并后删除分支；不保留长期分支，不引入无意义
   的合并提交。
5. 每个 PR 必须通过轻量 CI 并填写 `.github/pull_request_template.md`；修复类 PR 必须先按
   《根因收口与契约化方案》第 1 节判类并填写类登记号、同类清点与回归用例。
6. 涉及产品行为、引擎/宿主/GPU/固件准备逻辑的重验证不在 CI 内运行，须按 CONTRIBUTING.md 第 5 节
   在本地真实环境执行，并在 PR 与检验报告记录命令、环境与实测数据；没有实测的结论不得写成已验证。
7. 维护者与并行代理遵守“一个分支、一个写者”：不同会话不得同时修改同一文件；合并前先同步
   `origin/main`，发现工作树有未提交改动或并行写者时先停下核对。

## 2. 分支命名

| 前缀 | 用途 | 示例 |
| --- | --- | --- |
| `feat/<issue>-<slug>` | 新功能、新能力 | `feat/12-gpu-handshake` |
| `fix/<issue>-<slug>` | 缺陷修复 | `fix/15-cvmserver-signal11` |
| `refactor/<issue>-<slug>` | 结构性整改、契约落地 | `refactor/8-intel-root-spec` |
| `docs/<issue>-<slug>` | 文档、模板、规范 | `docs/3-git-workflow` |
| `test/<issue>-<slug>` | 测试、探针、验收脚本 | `test/9-probes-in-repo` |
| `chore/<issue>-<slug>` | 构建、脚本、维护 | `chore/10-ci-lightweight` |
| `release/vXX.XX` | 版本号同步与发行准备（可选） | `release/v00.12` |

- 分支从最新 `origin/main` 创建；`<issue>` 为关联 Issue 编号，`<slug>` 使用小写英文与连字符。
- 分支生命周期以单个 PR 为限；合并后删除远端与本地分支。

## 3. Issue 与标签

- 模板：`.github/ISSUE_TEMPLATE/bug_report.yml`（缺陷）、`feature_request.yml`（功能建议）、
  `task.yml`（工程任务、契约整改与验收门）。
- Issue 必须写清：目标、范围（负责文件或模块）、验收标准（可重放命令或可核对结果）、依据文档；
  修复类任务注明判类与类登记号（若已分配）。
- 标签体系：`type/`、`area/`、`priority/`、`repair/` 四组；每个 Issue 至少一个 `type/`、一个
  `area/` 与一个 `priority/`，修复类再选一个 `repair/`。

| 标签组 | 标签 | 含义 |
| --- | --- | --- |
| 类型 | `type/feat` `type/fix` `type/refactor` `type/docs` `type/test` `type/chore` `type/release` | 变更类型 |
| 组件 | `area/kernel` `area/fwprep` `area/host` `area/gpu` `area/packaging` `area/tests` `area/docs` `area/ci` | 影响组件 |
| 优先级 | `priority/P0` `priority/P1` `priority/P2` `priority/P3` | P0 阻塞发布；P1 当前迭代必须完成；P2 排期跟进；P3 可选或长期 |
| 修复判类 | `repair/根因修复` `repair/单点适配` `repair/不适用` | 与《根因收口与契约化方案》第 1 节判类一致 |

- 里程碑：每个目标版本一个里程碑（当前 `v00.12`）；Issue 归入目标版本里程碑，未排期项不设里程碑。
- GitHub Projects 看板：当前令牌无 Projects 权限，未启用；启用后列（Todo / In progress / Done）
  只由 Issue/PR 状态驱动，不另建第二份名单。

## 4. 提交规范

- 主题：`<scope>: <祈使句说明做了什么与为什么>`，沿用仓库既有风格，如
  `kernel: write the framebuffer VBL fields at the panel refresh rate`、`docs: record the v00.11 GitHub release link`。
- 正文：动机、影响范围、验证方式；关联 `Closes #N`（合并关闭）或 `Refs #N`（部分完成）；
  不使用无信息量的 “update” / “fix”。
- 一个提交只做一件事，不混入无关格式化；生成物（`build/`、`work/`、`__pycache__`、临时日志、
  打包暂存、DEB）不得入库。
- 首方源文件带 `SPDX-License-Identifier: GPL-3.0-or-later`（`tools/fwprep/aea/` 为 MIT），
  `check_hygiene.py` 会检查。
- 文档、注释与提交说明只写可核验事实，遵守 AGENTS.md 第 7 节。

## 5. PR 与合并

1. 同步 `origin/main`，创建分支，按第 4 节提交并推送。
2. 在 GitHub 新建 PR：标题沿用提交主题，正文按模板填写关联 Issue、变更摘要、修复判类、验证清单、
   合规确认、已知限制与后续项；修复类 PR 必须给出判类、类登记号、同类清点与仓库内回归用例。
3. 等待 `CI` 工作流通过（卫生检查、Python/Shell 语法检查、`fwprep` 的 `gofmt` 与 `go test ./...`）；
   失败先修复再评审。
4. 评审：外部贡献须维护者批准；单人维护时执行自审，逐项核对模板与本地验收证据。
5. 使用 **Squash and merge** 合并：PR 标题作为提交主题、正文要点作为提交说明；合并后删除分支，
   Issue 由 `Closes #N` 自动关闭。
6. 合并后本地执行：

   ```bash
   git checkout main
   git fetch origin --prune
   git merge --ff-only origin/main
   ```

## 6. 修复判类与类登记号（接入点）

- 规则来源：[根因收口与契约化方案.md](根因收口与契约化方案.md) 第 1 节与 4.5。
- 任何修复类改动先判类：根因修复 / 单点适配；判为补丁（新增第二份名单、第二个写入者、依赖执行
  顺序成立）的拒收。
- 根因修复完成定义：改共同层（单一来源）+ 同类清点 + 仓库内可重放回归用例（`工程区域/tests/` 或
  `scripts/`）；已登记的类再次复发视为验收失败。
- 单点适配仅限根因不可控处（Apple 闭源、上游、发行版），须登记失效条件、复查点与审阅版本。
- 接入点：`AGENTS.md` §8、`工程区域/docs/第二阶段规划.md` §4、`CONTRIBUTING.md` §6 与
  `.github/pull_request_template.md`；`check_hygiene.py` 第 7 项校验这些标记，删除任一规则即 FAIL。

## 7. 版本与发布

- 版本号 `XX.XX`（显示 `vXX.XX`，DEB Version 为 `00.XX`）：整数位用于大功能或架构升级，小数位用于
  修复、优化与微调（AGENTS.md 第 1 节）。
- 版本号同步点按 CONTRIBUTING.md 第 4 节：`Edition.h`、`edition.py`、`build_deb.py`、
  `verify_release.py`、`SECURITY.md`、`README.md` 由 `check_hygiene.py` 校验一致，并更新该版本
  三件套文档（发行说明、使用说明、检验报告）、版本路线与开发历程。
- 发布只在版本 PR 合并到 `main` 后执行：

  ```bash
  GITHUB_TOKEN=... python3 工程区域/scripts/gh_release.py
  ```

  脚本创建 `vXX.XX` 标签与 Release，上传 `amd64-linmac26_<版本>_amd64.deb` 与 `SHA256SUMS`，不上传
  `InstallAssistant.pkg`；令牌只经环境变量传入，不写入仓库、命令参数或对话，Release 地址记入
  `开发历程.md`。
- 只在合并后的 `main` 上创建 tag；禁止移动或重打已有 tag，除非用户明确要求并在开发历程记录原因。

## 8. 轻量 CI（`.github/workflows/ci.yml`）

- 触发：`push`（所有分支）、`pull_request`（目标 `main`）、`workflow_dispatch`。
- 覆盖面（GitHub 托管 Ubuntu 运行器）：
  - `python3 工程区域/tests/check_hygiene.py --source-checkout`（源码检出不含被忽略的 DEB 与系统包，
    只校验交付目录顶层仅出现约定条目且含 `SHA256SUMS`；精确交付形状在本地验收与 `verify_release.py`
    强制执行）；
  - Python 源文件语法检查（`ast.parse`，不写 `__pycache__`）；
  - 仓库内 `.sh` 的 `bash -n` 语法检查；
  - `工程区域/engine/apfelkern/tools/fwprep` 的 `gofmt -l` 与 `go test ./...`。
- 不覆盖：`verify_release.py`、`scripts/test-root.sh`、`scripts/test-guest.sh` 与真实桌面复核；
  它们依赖 18.4 GB 系统包、解包系统根与真实内核启动，只在维护者本机按 CONTRIBUTING.md 第 5 节执行。
- CI 失败不得合并；绕过 CI 的合并按违规处理并回退。

## 9. 代理与并行会话

- 编码代理（主代理、子代理/专家）与本规范同等约束：必须建分支、提交、开 PR、按流程合并；不得直接
  提交或推送到 `main`。
- 团队并行时由主代理统一分派与集成；同一文件同一时间只有一个写者；子代理只改授权文件，完成后
  报告验证证据。
- 代理不得在输出或仓库中暴露令牌与隐私；操作 GitHub 的令牌取自本机配置（`~/.codebuddy/mcp.json`）
  或环境变量，不进入仓库、提交历史或 PR 文本。
- 每个会话开始先查看 `git status` 与最新 `origin/main`；发现未提交改动或并行写者先停下核对。

## 10. 建立记录与仓库设置

- 2027-01-01 建立：标签体系（22 个 `type/` `area/` `priority/` `repair/` 标签）、里程碑 `v00.12`、
  首批任务 Issue、轻量 CI 工作流与 `check_hygiene.py` 第 8 项 Git 工作流接入门禁。
- 仓库设置要求（`Settings → Branches` 对 `main`）：Require a pull request before merging、Require
  status checks to pass（`CI` 的两个作业）、Do not allow force pushes、Do not allow deletions、
  Automatically delete head branches；令牌无 Administration 权限时由维护者手工启用。
