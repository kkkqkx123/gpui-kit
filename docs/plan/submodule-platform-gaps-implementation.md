# 平台集成缺口实施案：tray / autostart / global-hotkey

状态：实施中
日期：2026-12-01
依据：`docs/plan/submodule-platform-gaps-tray-autostart-hotkey.md`（立项口径）与各 submodule 内 `docs/plan/*-gaps-*`（平台事实来源）
约束沿用宿主文档：只改三个 submodule 内原有模块；不新建替代模块、不增新包；不做向后兼容；合并验证次数，禁止反复编译，编译输出先落文件再过滤。

## 0. 基线核对（勘察结论）

上一轮已落地的改动，本轮只核对不重做：

- **global-hotkey**：`global-hotkey-platform-gaps-fix-plan.md` 阶段一~三已在代码中——核心 `Manager` 记录创建线程与已注册集合、注销销账并调用系统注销、`clear` 遍历销账、线程不符报错；宿主后端为可克隆句柄并随桥接任务持有、桥接循环异步接收、注销消息同时清理内存表与系统抓键、注册句柄析构在创建线程同步注销否则经通道转交；按键转换直接构造修饰位并复用上游单键解析，`cmdorctrl` 按目标系统落点，展示按平台区分 Cmd/Super，单测齐备；空心平台模块已删，`PlatformHotkeyBackend` 别名迁入 backend.rs。
- **autostart**：`autostart-platform-gaps-fix.md` 三阶段文档澄清基本落地——内核存在性语义、标识清洗规则、参数生效范围、幂等含义、主线程约束齐备；三后端结构体说明各带平台限制；README 中英平台机制/说明已同步；探针 `verify` 已实现"启用→断言平台痕迹→禁用→断言消失"往返，`StartupApproved` 只读上报已在探针内。
- **tray**：`tray-code-solvable-fixes.md` 的结论经源码核实补充——上游 `tray-icon` 0.20.1 的 `tray_proc` 已处理 `TaskbarCreated` 广播（`remove_tray_icon` + `register_tray_icon`），其隐藏窗口为顶层窗口可收广播，GPUI 主线程消息泵覆盖。即"资源管理器重启后重注册"由上游自带，库内恢复监听按该文档推迟，本轮以文档与探针验证指引承接。

## 1. 阶段划分

### 阶段一：global-hotkey（子模块方案阶段一~三核对 + 宿主文档热键项）

1. 核对阶段一~三实现（见基线），仅补遗漏。
2. **冲突归因**：核心 `Manager::register` 包装上游错误。上游 0.9 `Error` 已区分 `AlreadyRegistered(HotKey)` 与 `FailedToRegister(String)`（字符串携带平台码），包装为："该组合已被系统或其他应用占用"提示并保留系统码原文；不新增错误包。
3. **可用性翻转对账**：`GlobalHotkeyBackend` 可用性改为内部可变（原子量），新增 `recheck`——不可用时做懒重探（Linux 重探 X11 连通、重建管理器），翻转为可用时按注册表对账重抓现存热键；触发点在现有桥接循环与 `is_available()`/注册入口，不新增常驻监听线程。睡眠锁屏在 X11 下抓键存续，写入文档。
4. **探针会话上报**：扩展现有 `gpui-examples` 示例，启动先报会话类型（`XDG_SESSION_TYPE`/`WAYLAND_DISPLAY`/X11 连通探测）与 `is_available()`，纯 Wayland 断言可用为假且注册报错。
5. **文档**：核心与宿主文档写明 Wayland 原生演进方向（桌面门户全局快捷键、KDE 全局加速总线或合成器扩展，另立方案）；会话探测为尽力而为的快速失败；单例常驻与混用约束；README 中英同步。

### 阶段二：autostart（文档三阶段收尾 + 探针只读上报）

1. 宿主层文档补齐：`_cx` 应用句柄形参保留缘由；裸用内核与经宿主使用的选择关系。
2. README 中英补强：macOS 回退路径不触发加载器、带参启动的包装脚本方向；沙箱与无桌面会话形态（Flatpak/Snap/systemd 用户单元）作为平台说明；探针 `verify`/`probe` 命令用法。
3. 探针只读上报扩展（不改库行为、不新增注册分支）：
   - Linux：系统级自启动目录（`/etc/xdg/autostart` 等）同名条目扫描；systemd 用户单元可用性；Flatpak（`/.flatpak-info`）与 Snap 环境检测。
   - Windows：`StartupApproved` 存在性（已有）；启动文件夹同名项存在性；计划任务同名项只读查询（`schtasks /query`）。
4. 注册分支（systemd 用户单元、Flatpak 门户、任务计划延迟/提权）**本轮不实现**，理由：子模块 gaps 文档明确本轮不改注册行为；宿主文档验收仅覆盖主路径探针往返；本机无法验证 Linux/macOS 路径。§4 的分支形态（原后端内按职责分支、不另起模块、不解析未公开二进制）作为后续立项输入记录于文档。

### 阶段三：tray（可见性判定 + 文档附录 + 探针输出）

1. **首加可见性判定**：`create_backend` 在 `NIM_ADD` 成功后以 `TrayIcon::rect()` 单次查询区分"已接受"（`None`，保持 `Registering`）与"已放置"（`Some`，置 `Available` 并缓存矩形）；`TrayAvailability::Registering` 语义扩为"已注册但放置未确认"（Linux 注册在途 / Windows 已接受未放置）。翻转路径：事件携带矩形（驱动 `store_rect` 处）与 `set_visible(true)` 成功后复查，均经 `set_availability_and_notify`；不引入定时轮询，`set_visible(false)` 不影响可用性。
2. **恢复逻辑**：库内不加监听（上游已重注册，见基线）；文档写明事实与边界——上游静默重注册不通知，矩形缓存随下一次事件刷新；探针保留 `--renotify` 手工复显与矩形轮询作为判定依据；验证步骤（重启 explorer 后观察图标恢复与 `rect` 恢复）写入探针说明，按宿主文档 §5 在真实会话主机人工验证后方可视为合入。
3. **坐标与矩形语义**：只改文档与探针输出，不改事件结构——激活坐标仅为提示、不可锚定弹窗；Linux 与 macOS 矩形恒空；Windows 以矩形是否可查询区分可见。
4. **发行版指引附录**：以 `docs/archive/linux-compositor-hosts.md` 为基础，在 README（中英）增补"按桌面环境的宿主要求 ↔ 探针三态（Dbus/Watcher/WontShow）对应表"，不引入 XEmbed 回退。

## 2. 验收（一次性合并验证）

- global-hotkey：`cargo test -p global-hotkey-core` + 宿主 `cargo check`；冲突归因与翻转逻辑补核心单测。
- autostart：`cargo test`（含 demo 单测）+ 探针只读上报在 Windows 实跑 `probe`。
- tray：`cargo check`/单测；探针 Windows 实跑观察矩形轮询输出与放置判定。
- 三者一次性完成，编译输出落文件后过滤；core-purity 脚本全过；不改公开包名，不升级版本号与快照 pin。
- 人工验收项（按宿主文档 §5，须真实会话主机）：tray 资源管理器重启恢复、首加复显；autostart 注销重登启动；hotkey X11 键入注入与纯 Wayland fail-fast。

## 3. 与宿主文档 §4 的偏差说明

仅一处：autostart 新形态（systemd 用户单元、Flatpak 门户、Windows 任务计划延迟/提权）本轮不做库内注册分支，改为探针只读上报 + 文档记录（见阶段二第 4 点）。其余按 §4 就地实施。
