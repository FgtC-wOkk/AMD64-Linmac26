# 类登记号与单点适配例外台账

> 依据：《软件工程方向》§4.2、§9 决策 9；《根因收口与契约化方案》§4.5。台账单一来源即本文件，修复类 PR 在本文件追加行，由评审核对；不另建第二份名单。
>
> 编号规则：`<机制>/<语义类>#<两位序号>`。机制取值：`MACH`、`BSD`、`IOKit`、`FS`、`VM`、`GPU`、`HOST`、`FW`、`UI`。语义类为该机制下可复现的症状族（短横线英文）。
>
> 修复类 PR 填写：类号（已有类复发时引用旧类号并在“复发记录”追加一行；新类在本文件新建一行）、同类清点、仓库内可重放回归用例。回归用例列写明脚本/测试路径；标“待补”的条目在 v00.13 #9-b / #9-a 落地时绑定。

## 一、已登记类

| 类号 | 机制 / 语义类 | 首次登记 | 典型复现 / 症状 | 根因与修复位置 | 回归用例 / 探针 | 复发记录 |
| --- | --- | --- | --- | --- | --- | --- |
| `IOKit/registry#01` | IOKit / 注册表身份属性缺失 | v00.10（v00.12 收口） | Tauri 类应用读根注册表释放 NULL CFString；旧根缺 `IOPlatformUUID` 等 | `intel_registry.go` `buildIntelRegistry`；v00.12 `intel_root_spec.go`/`ensureIntelRegistry` 在 `-fix` 校验补齐 | `工程区域/tests/check_intel_root.py`；`tools/fwprep/intel_registry_fix_test.go` | 无 |
| `MACH/thread_info#01` | MACH / `thread_info` 调度 flavor 未实现 | v00.10 | Safari/AppleH264SW 建线程后 `thread_info` flavor 10–12 返回 `KERN_INVALID_ARGUMENT`，视频进程 signal 11 | `kernel/signals.cpp` 补齐 `THREAD_SCHED_TIMESHARE/RR/FIFO_INFO`（10/11/12） | 待补（需可重放探针） | 无 |
| `MACH/thread-port#01` | MACH / 新线程端口发布时序 | v00.10 | `thread_info(port)` 找不到刚创建线程的 `ThreadHost` | `kernel/threads.cpp` `bsdthread_create` 等待端口发布握手 | 待补（需可重放探针） | 无 |
| `IOKit/iosurface#01` | IOKit / IOSurface 扩展像素与附件键 | v00.10 | 系统设置壁纸“动态壁纸”缩略图全黑（`datalen=0 sum=0 nz=0`） | `kernel/iosurface.*` 吸收上游扩展像素/plane base 偏移/附件键/out-of-line 输出 | 待补（`il-iottest` 探针重建中，见 #9-a） | 无 |
| `BSD/kqueue#01` | BSD / kqueue 与 AF_UNIX `SO_TYPE` | v00.07–v00.09 | 元宝 / WorkBuddy 启动失败（kqueue/AF_UNIX 语义缺失） | 按《工程意识》教训台账记录位置修复（细节见《版本路线与已知限制》） | 待补 | 无 |
| `VM/overcommit#01` | VM / 128 GiB 预留 overcommit 与远程映射冲突 | v00.07–v00.09 | 大预留与 Gigacage 远程映射/VM 布局冲突 | 按《工程意识》教训台账记录位置修复 | 待补 | 无 |
| `IOKit/vbl#01` | IOKit / 显示 VBL 字段写入 | v00.10 | 面板刷新节拍/VBL 字段未按显示时序写入 | 按《版本路线与已知限制》记录位置修复 | 待补 | 无 |
| `HOST/fwprep-order#01` | 宿主 / fwprep 启动链顺序依赖与分类表冲突 | v00.12 | `-fix` 只走 prune 删掉 `mobileassetd`，补回它的 `keep` 只在依赖 `AppSSOAgent.plist` 的 `-launchd` 里执行；9 张表存在交叉 | v00.12 `#5-a`：`intelRootSpec` 9 表合并 + 构造期互斥校验 + `mobileassetd` 定案 keep；完整 `reconcileIntelRoot` + `-sync` 在 v00.13 `#5-b` | `go test ./...`：`TestIntelRootSpec*`、`TestKeepIntelJobs`、`TestIntelRegistry*` | 无 |

## 二、候选类（已撞到，待定位后登记）

| 候选 | 现象 | 当前状态 | 归属 Issue |
| --- | --- | --- | --- |
| `UI/bilibili-skeleton`（暂名） | B 站首页部分推荐卡片停留骨架占位，30 s 仍未加载 | 未定位 | #14 |
| `GPU/cvmserver-signal11`（暂名） | `OpenGL` 辅助服务 CVMServer 启动 signal 11 退出一次，不影响 Safari 视频/页面/下载 | 未定位 | #14 |
| `IOKit/heic-zero-pixels`（暂名） | 重建 `il-iottest` 时 ImageIO 打开 `thumbnail.heic` 成功、尺寸 214×130，但 `CGDataProviderCopyData` 返回 NULL、位图绘制全 0；同接口 PNG 正常 | 待查（探针接口或内核 HEIC 路径） | #9-a |

## 三、单点适配例外台账

> 每条单点适配（非根因修复）必须在这里登记失效条件、复查点与审阅版本；到期未复查视为违规（《根因方案》§1、§8）。

| 例外号 | 位置 / 内容 | 理由 | 归属类 | 失效条件 | 复查点 | 审阅版本 | 回归 / 门禁 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `SPA-01` | `kernel/macos.go` `macDisabledDaemons` 禁用 `com.apple.wallpaper.export`（及 `wallpaper.export` 不在 launchd 集合） | 无 Metal 动态壁纸渲染时该守护进程启动崩溃弹窗 | `UI/wallpaperexportd`（候选，未登记类号） | C3 握手 + 新 GPU 栈复测崩溃通过后解禁；未通过则继续禁用 | v00.14（GPU 成套升级后） | v00.12（v00.13 继续审阅） | `verify_release.py` launchd 集合断言 `wallpaper.export` 不在（#9-b 新增） |
| `SPA-02` | 旧 C++ 参考宿主目录 `ilinuxamd/` 保留原名、默认不构建 | 待决策 1（打 tag 归档后移出主树，先迁 `ilinuxamd.svg`） | `HOST/legacy-host`（候选） | 归档 PR 完成（迁出图标后删除/归档目录） | v00.15 前 | v00.12（v00.13 继续审阅） | `check_hygiene.py` 版本一致性仍读取 `ilinuxamd/Edition.h` |
