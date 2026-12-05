# 向上游 CPUI 仓库提交 Issue 的策略分析

- 分析日期：2026-12-03
- 依据：`docs/cpui/tray-cpui-support-analysis.md`（下称"前文"）识别的三项 CPUI 前置约定
  （3.1 异步驱动公约、3.2 图标转换约定、3.3 快捷键名映射表）。
- 目标仓库实测：`E:/project/cpui`，`cpui` / `cpui-render` 已发布 0.1.3，
  版本策略见 `docs/versioning.md`（0.1.0 起冻结 public API，minor 版本即可 breaking）。

## 1. 目标仓库的实际情况（对提交方式的影响）

逐条核对了 CPUI 仓库的贡献设施，直接影响 issue 的写法与拆分：

| 观察 | 出处 | 对提交的影响 |
|---|---|---|
| 要求"较大变更（新 widget、public API 变更）先开 issue 对齐设计" | `CONTRIBUTING.md` 开篇 | 三项约定都涉及 public API 语义，走 issue 先行是仓库自身的流程要求，不是我们的偏好 |
| Feature 模板三段：`What you are building`（需求本身，而非具体 API）/ `How it might look in code`（API 草图，可选）/ `What you do today instead` | `.github/ISSUE_TEMPLATE/feature_request.yml` | 正文按此三段组织；"今天怎么凑合"一栏正好放前文的临时方案（自带线程、`Bitmap::from_rgba` 单 scale 直转等） |
| 0.1.0 后的 roadmap 有一项"unstyled base widgets"等按需扩展机制 | `docs/roadmap.md` | 3.2/3.3 属于"语义归 CPUI 所有"的冻结决策，比功能请求更接近"补一份约定文档"，issue 里应强调是**语义拍板**而非加代码 |
| 仓库有中英双语 README 与 CONTRIBUTING | `.github/CONTRIBUTING.zh-CN.md` 等 | issue 可用英文写（面向上游维护者更稳妥），正文避免依赖本仓库内部代号 |
| `unsafe_code = "deny"`、依赖需理由（可执行体积是预算） | `CONTRIBUTING.md` Conventions | 3.1 方案 B 若引入执行器/依赖，issue 中要主动回应"依赖与体积"这一上游敏感点 |
| 默认分支 `dev`，PR 必须过 `scripts/check.sh` | `CONTRIBUTING.md` | 只影响后续 PR，issue 阶段无需动作 |

仓库 URL：issue 模板未在本地文件中写明托管平台（无 `.github` 中的 issue 链接），
提交前以 `Cargo.toml` 的 `repository` 字段为准定位上游 issue 区。

## 2. 拆分策略：一主两辅，不合并为单 issue

三项约定性质不同，合并提交会让维护者只能整体回复或整体搁置：

- **3.1 是阻塞项且是二选一的架构决策**（自带线程 vs 框架补最小执行器），
  需要维护者明确表态，单独成 issue 最可能得到明确回答；
- **3.2 是图像语义冻结**（多 scale、templated、Named、错误语义四小问），
  问题集中在一个类型（`Bitmap`）的语义边界，适合一份 issue 内列清单逐项确认；
- **3.3 是输入语义映射表**，复用 `global-hotkey/host-cpui` 已验证实现，
  更像"请求把这张表收录进 CPUI 文档或 API"的轻量提案。

顺序上先发 3.1（阻塞项，回复周期最不可控），3.2、3.3 随后发出，
三者互不引用为依赖，便于上游独立采纳。

## 3. 各 issue 的要点设计

### Issue A：异步驱动公约（对应前文 3.1）

- 标题方向：`Convention for driving an async PlatformDriver-like loop without a built-in executor`
- **What you are building**：下游 satellite（tray 后端、系统快捷键后端）的驱动层是
  `async fn run()` 形态；CPUI 无内置异步执行器，请求一份官方公约：允许 satellite 自带
  专用线程 `pollster::block_on` 驱动（方案 A），或由 CPUI 提供最小后台执行器 /
  `block_on` 公约（方案 B）。
- **How it might look in code**：给方案 A/B 各一小段示意，重点标注方案 B 新增依赖的
  体积代价，主动回应"依赖需理由"的约定。
- **What you do today instead**：方案 A 已在 `global-hotkey/host-cpui` 落地并可编译；
  Linux 侧 `ksni` 上游要求 Tokio runtime 的事实作为约束依据（前文已经 ctx7 确认）。
- 附证：`global-hotkey/crates/host-cpui/src/service.rs`、`tray` core 的
  `PlatformDriver::run` 与 Linux `drive_loop`。

### Issue B：图像转换语义（对应前文 3.2）

- 标题方向：`Clarify Bitmap semantics for multi-scale and named icons`
- 正文按模板三段组织，把四个小问题列为清单请维护者逐项拍板：
  1. 多 scale 位图取 1x 还是按显示器 scale 选择；
  2. macOS `is_templated` 有无对应语义或是否建议忽略；
  3. 命名图标（`Named`）策略：是否支持主题名，Windows 不支持是否如实透出；
  4. 错误语义：`Bitmap::from_rgba` 静默 `Option` 还是提供上抛错误的变体。
- **What you do today instead**：host 侧自写 `TrayIconBitmap -> Bitmap` 转换函数，
  规则未冻结前按"只取 1x + 失败上抛"处理。
- 语气强调：实现大概率是 host 侧一个函数，不动 CPUI 代码；请求的是**规则归属**。

### Issue C：快捷键名映射表（对应前文 3.3）

- 标题方向：`Canonical key-name mapping for accelerator conversion`
- **What you are building**：一份 CPUI 所有、供各 satellite 共用的
  `KeyCode`/`Key` → 原生 accelerator 名的对应约定；`Key` 是 `#[non_exhaustive]`，
  映射表需约定未知键的处理（注册期报错 + `from_str` 逃生口）。
- **How it might look in code**：贴 `global-hotkey/host-cpui` 已验证的
  `hotkey_from_cpui` / `cpui_key_name` 片段作为草案。
- 形态建议向维护者给出选项：进文档（约定表）、进 API（一个公共转换函数）、
  或暂不收录（各 satellite 自持）。轻量提案，降低上游负担。

## 4. 提交流程与后续动作

1. 从 `Cargo.toml` 的 `repository` 字段定位 issue 区，按 `feature_request` 模板开三个 issue；
2. issue 全部用英文；链接本仓库公开可访问的 host-cpui 代码路径作为佐证，
   避免要求维护者读 gpui-kit 内部文档；
3. 收到 3.1 的拍板后更新 `docs/cpui/tray-cpui-support-analysis.md` 的结论行，
   再启动 `tray-host-cpui` 动工（前文第 5 节顺序不变）；
4. 3.2/3.3 无论结论如何，把确认结果记入同一文档的 3.2/3.3 小节；
5. 若上游倾向方案 B 或收录映射表进 API，后续 PR 需按仓库约定：
   目标分支 `dev`、`scripts/check.sh` 全过、`CHANGELOG.md` 记录、public item 带示例文档。

## 5. 风险与备注

- 上游可能把三项都归为"下游自决"（尤其 3.1 方案 A 本就是零框架改动），
  issue 需明确请求的不是代码而是**官方背书与语义归属**，否则约定无约束力；
- `cpui` 处于 0.1.x 冻结期，`#[non_exhaustive] Key` 的映射表若进 API，
  上游可能推迟到 minor 版本；方案 A 动工不依赖该结论；
- 仓库本地路径 `~/code/cpui`（前文证据索引）与 `E:/project/cpui`（本次实测）内容一致，
  以本次实测为准。
