# autostart 新形态注册机制设计方案：systemd 用户单元 / Flatpak 门户 / Windows 任务计划

状态：待评审
日期：2026-12-01
依据：`docs/plan/submodule-platform-gaps-tray-autostart-hotkey.md` §4 自启动项（新形态按职责分支留在原后端内）与 `crates/autostart/docs/plan/autostart-platform-gaps-fix.md`（语义澄清已完成）
范围：只改 `crates/autostart` 内原有模块（`core/src/backend/{linux,windows}.rs`、`autostart.rs`、宿主层与 README），不新建替代模块，不升级版本号与 GPUI 快照 pin
约束：不做向后兼容；合并验证次数，编译输出先落文件再过滤；不解析未公开二进制做库内判定；不引入常驻监听线程

## 1. 目标与非目标

目标：在现有桌面条目 / 运行键 / SMAppService 主路径之外，提供三个可选注册机制，覆盖无桌面会话与沙箱形态、任务计划延迟与提权场景。

非目标（沿用既有口径）：

* 不统一跨平台注册标识，不比对存量参数与可执行路径一致性。
* 不接管任务管理器批准态、桌面环境显示条件、LaunchAgent 主动加载——这些保持探针只读上报。
* 不在库内拼装 macOS 启动器，不解析 `StartupApproved` 未公开二进制。

## 2. 公共 API 形状

单一机制选择点，避免逐平台新方法扩散：

```rust
/// 注册机制。默认值即各平台既有主路径；非默认机制仅在其目标平台可用。
#[non_exhaustive]
#[derive(Clone, Debug, Eq, PartialEq, Default)]
pub enum RegistrationMechanism {
    /// Linux: XDG autostart 桌面条目；Windows: `HKCU\...\Run`；macOS: `SMAppService`/回退代理。
    #[default]
    Native,
    /// Linux only：systemd 用户单元（`WantedBy=default.target`）。
    SystemdUserUnit,
    /// Linux only：Flatpak 后台门户（`org.freedesktop.portal.Background`）。
    FlatpakPortal,
    /// Windows only：任务计划（登录触发，可延迟、可提权）。
    ScheduledTask,
}
```

* `AutostartBuilder` 新增 `with_mechanism(mechanism: RegistrationMechanism) -> Self`（`with_` 前缀，符合公开类型跨缝规范）与读取器 `mechanism()`。
* 平台不匹配在 `build()` 时报 `Error::InvalidConfig`（如 Windows 上选 `SystemdUserUnit`），不在运行时静默降级。macOS 上所有非 `Native` 机制一律 `InvalidConfig`（macOS 无第二注册形态）。
* `AutostartStatus` 不加变体：`Enabled/Disabled/RequiresApproval` 语义对三种新机制同样成立；`Error(String)` 携带机制名前缀（`systemd-user-unit: ...`）便于归因。
* `registration_id()` 语义不变；systemd 单元名与桌面条目同名（沿用 Linux 清洗规则）。

## 3. systemd 用户单元（Linux）

主实现落在 `core/src/backend/linux.rs` 内新增分支函数，不另起模块：

* `enable`：写 `~/.config/systemd/user/<id>.service`（`[Unit] Description` + `[Service] Type=exec, ExecStart=<exe> <args…>` + `[Install] WantedBy=default.target`），随后 `systemctl --user daemon-reload && systemctl --user enable <id>.service`（`std::process::Command`，不做守护进程通信）。
* `disable`：`systemctl --user disable <id>.service`，成功后删除单元文件；文件已缺席视为成功（幂等）。
* `status`：单元文件存在且 `systemctl --user is-enabled` 输出 `enabled` 为 `Enabled`；仅文件存在报 `Disabled`（等同被外部开关拦截的既有语义），文件缺席报 `Disabled`。
* 失败模式：`systemctl` 不在 PATH 或 `XDG_RUNTIME_DIR` 无用户总线（无 systemd 会话）→ `Error::NativeMessage`，报机制不可用而非静默成功。
* 参数生效范围：`ExecStart` 消费路径与参数（与桌面条目一致）。

## 4. Flatpak 后台门户（Linux，feature-gated）

* Cargo feature `flatpak-portal`（默认关闭），仅在 feature 开启时编译该分支；依赖 `zbus`（可选依赖，置于 feature 后），避免为库内一个分支引入无条件 D-Bus 栈。
* `enable`：检测 `/.flatpak-info`（不在沙箱内报 `Error::InvalidConfig`）；调用 `org.freedesktop.portal.Background.RequestBackground`，参数 `reason`、`autostart=true`、`dbus-activatable=false`、`command=<exe 文件名>`；沙箱内路径重写遵循门户约定（应用须已在Flatpak 清单中声明对应的 background 权限）。
* D-Bus 调用使用 `zbus` 的 blocking API（`zbus::blocking::Connection::session()`），在调用线程上同步完成，不引入 async runtime 或常驻监听线程。
* `disable`：再次 `RequestBackground` 且 `autostart=false`（门户无独立撤销调用，语义为覆盖刷新）；库内不追踪门户内部状态。
* `status`：读 `~/.config/flatpak/autostart/...` 或门户返回值不可靠，直接报 `Error::NativeMessage("status not queryable through the portal")`——存在性语义在该形态下不成立，明确报错优于误导。
* 文档写明：门户路径下 `exe_path`/`args` 仅传递主命令，沙箱内相对可见性由门户裁决。

## 5. Windows 任务计划（延迟 / 提权）

* 实现落在 `core/src/backend/windows.rs` 内，通过 `windows` crate 的 Task Scheduler COM API（新增 features：`Win32_System_TaskScheduler`、`Win32_System_Com` 及关联项），运行 `ITaskService`：
  * 任务名沿用 `config.app_name`（注册表值名习惯，逐字保留），路径 `\`（根文件夹）。
  * 触发器 `ILogonTrigger`；登录延迟用 `ILogonTrigger::Delay` 表达（ISO8601 duration 字符串，如 `PT5M`）。不使用 `StartBoundary` 拼装相对时间——它是绝对时间戳，语义不对。延迟参数走机制级选项：

```rust
/// `ScheduledTask` 机制的任务参数；字段私有，builder 构造（consuming 风格，
/// 与 `AutostartBuilder` 一致；读取器 `delay()` / `is_elevated()`）。
pub struct ScheduledTaskOptions { /* delay, elevated, ... */ }
impl ScheduledTaskOptions {
    pub fn with_delay(self, delay: Duration) -> Self;
    pub fn with_elevated(self, elevated: bool) -> Self;
}
```

  * 挂载点：`AutostartBuilder` 新增 `with_scheduled_task_options(ScheduledTaskOptions) -> Self` 与读取器 `scheduled_task_options()`；仅当 `mechanism == ScheduledTask` 时消费该选项，其他机制下携带了选项报 `Error::InvalidConfig`。

  * 提权：`Principal.RunLevel = TASK_RUNLEVEL_HIGHEST`；当前进程未以管理员令牌注册时系统仍接受定义但登录后需要 UAC 批准——文档写明该边界，库内不做提权检测。
  * `disable`：`ITaskFolder::DeleteTask`；不存在视为成功（幂等）。`status`：`GetTask` 存在且 `Enabled` 为 `Enabled`。
  * 不读取任务二进制内容，不做批准态判定（沿用"不解析未公开二进制"约束）。
* `with_args`/`with_exe_path` 在该机制下完整生效（写进任务定义的 `ExecAction`）。

## 6. 宿主层与探针

* 宿主 `Autostart` builder 透传 `with_mechanism`，线程校验与 `_cx` 形参语义不变。
* `autostart_demo` 扩展 `--mechanism <name>` 选项，`verify` 往返按所选机制断言痕迹（systemd：`systemctl --user is-enabled` + 单元文件；任务计划：`schtasks /query` 只读复核；门户：仅在 Flatpak 沙箱内可跑）。
* README 中英平台机制表补三行新机制及其限制，与代码文档同步表述。

## 7. 验收

* 核心单测：单元文件内容与转义、机制选择校验（平台不匹配报 `InvalidConfig`）、builder 链路；任务计划仅测 builder 与配置组装，不测 COM 调用。
* Windows 主机一次性验证：任务计划分支实跑往返（`enable → schtasks /query → disable → query 空`）；Linux 分支以 `cargo check --target x86_64-unknown-linux-gnu` 编译检查，运行验证交 CI 矩阵或 Linux 主机。
* systemd/Flatpak 运行行为以人工登录/注销确认（探针往返 + 注销重登），与既有验收口径一致。

## 8. 实施顺序

1. API：`RegistrationMechanism` + builder 接线 + 平台校验（可先行合入，默认行为不变）。
2. systemd 用户单元分支 + 单测 + README。
3. Windows 任务计划分支 + Windows 主机往返验证。
4. Flatpak 门户分支（feature-gated，依赖最后引入）+ 沙箱人工验证清单。
