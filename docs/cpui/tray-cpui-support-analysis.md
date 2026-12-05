# tray 补充 CPUI 支持：需 CPUI 先提供的功能

- 分析日期：2026-12-02
- 背景：`docs/gpui-kit-submodule-analysis.md` 判定 `tray`「可行但改造面最大，待 `host-cpui`」。该 `host-cpui` 已于上游 `gui-tray` `a1b24c3` 落地并通过编译验证。
  本文档回答：如果要补 `tray-host-cpui`，CPUI 侧需要先提供哪些功能。
- 方法：对 `crates/tray` 内 `core` / `host-gpui` / `host-egui` 三实现做静态对比，
  以 `global-hotkey/host-cpui`（已落地、编译验证）为桥接范本，以 CPUI 本体源码为能力基线，
  另用 ctx7 查 `ksni` 上游约束做交叉确认。
- 结论先行（2026-12-05 更新）：三项均已收口——异步驱动按 A 落地（#111 关闭为 not planned），
  快捷键名由 CPUI #214 的 `Shortcut::to_text` 统一（待 0.1.4 发布后替换本地表），
  图标转换仍按 3.2 的临时规则（只取 1x，带 `Result` 错误）实现。`tray-host-cpui` 已在
  `gui-tray` `a1b24c3` 落地并通过编译验证。

## 1. 对比基线：gpui 与 egui 两个 host 的差异

`host-gpui` 与 `host-egui` 共享同一 `core`（`backend trait + 平台模块 + null 回退 + 可用性探测`），
差异全部在 host 侧。这份差异清单就是 `host-cpui` 的工作清单：

| 维度 | `host-gpui`（`crates/tray/crates/host-gpui/src`） | `host-egui`（`crates/tray/crates/host-egui/src`） | `host-cpui` 应学谁 |
|---|---|---|---|
| 驱动执行 | `cx.spawn` 跑 `driver.run()`，另起 pump 任务 `recv_async`（`tray.rs`） | `std::thread::spawn + pollster::block_on(driver.run())`（`tray.rs`） | egui：CPUI 无内置异步执行器，只能自带线程 |
| 事件泵送 | 后台 `AsyncApp::update` 分发 | `pump(&self, ctx: &egui::Context)` 帧顶 `try_recv` drain，`request_repaint_after(100ms)` 兜底（`tray.rs`） | global-hotkey/host-cpui 模式：`pump(&mut Ui)` + `Waker::wake()` 事件驱动，比 egui 轮询更好 |
| 分发目标 | `gpui::Action`（`AnyAction`）+ `FnMut(&mut gpui::App)` 回调（`dispatch.rs`、`menu.rs`） | 纯 `FnMut()` 回调（`dispatch.rs`） | global-hotkey/host-cpui 模式：`ActionTrigger`（`ui.trigger`）+ `FnMut(&mut Ui)`（见第 2 节） |
| 菜单加速器 | `gpui::Keystroke` → `TrayAccelerator` 翻译（`menu.rs::accelerator_of`） | 直接使用 `TrayAccelerator` | 需新增 `Shortcut -> TrayAccelerator` 映射（见 3.3） |
| 左键行为 | `left_action: Option<AnyAction>` | `on_activate: Mutex<Option<ItemCallback>>` | 按 global-hotkey/host-cpui 的 `Ui` 回调风格重做 |
| 状态联动菜单 | `bind_menu(Entity + cx.observe)`，状态变自动 rebuild | 无 | 不需要（见 4.2） |
| 订阅 | `gpui::Subscription` | 自带 `TraySubscription{id}` + `Drop::remove` | 自带轻量订阅，不需框架支持 |

## 2. CPUI 已有、无需新增的能力

以下能力 CPUI 本体已提供，`tray-host-cpui` 直接复用已验证模式即可，不构成前置缺口：

- **跨线程唤醒与帧顶泵送**：`cpui::Waker`（`cpui/crates/cpui/src/app.rs`）、`Ui::waker()`（`ui.rs`）。
  `global-hotkey/host-cpui/service.rs::pump(&self, ui: &mut Ui)` 已沉淀范本：
  后台线程 `flume` → `waker.wake()` → 在 `App::ui` 顶部 `set_waker(ui.waker())` 后 drain。
  tray 侧把 `host-gpui` 的 `cx.spawn` 双任务换成此模式即可。
- **动作分发**：`Action` trait + `actions!` + `Keymap` + `Ui::trigger` / `Ui::action`
  （`cpui/crates/cpui/src/action.rs`）。`global-hotkey/host-cpui` 已验证
  `ActionTrigger = Box<dyn for<'a> Fn(&mut Ui<'a>) + Send + Sync>` 经 `ui.trigger(action)`
  落到同帧 `ui.action(action)`。tray 菜单项分发照抄：动作形走 `trigger`，回调形走
  `FnMut(&mut Ui, TrayEvent)`，锁内取快照、用户代码锁外执行（与 hotkey 一致）。
- **主线程约束可满足**：macOS `NSStatusItem` 要求主线程创建；`cpui::run` 循环就在主线程，
  只需文档约定 `Tray::new` 在 UI 线程调用（同 `host-egui` 文档写法）。
- **原生菜单与 CPUI 菜单无关**：tray 菜单是 OS 原生菜单，`ResolvedMenu`
  （`core/menu.rs::resolve_menu`，含重复 id 与 `:` 禁止校验）直接喂后端；
  `set_menu` / `show_menu` / `set_tooltip` / `set_title` / `request_attention`
  均为后端直调。CPUI 的 `Menu` / `MenuBar` / `ContextMenu` / `menu_bar` 无需为 tray 新增任何支持。
  tray 菜单加速器同样 Display-only（core 注释），不抓取系统快捷键，
  与 global-hotkey 的系统抓取是两回事，不可混淆。
- **订阅句柄不需框架支持**：照 `host-egui` 自带 `id + Drop::remove` 实现即可。

## 3. 需 CPUI 先提供/先拍板的三项

### 3.1 异步驱动公约（已解决：按 A 落地）

- 事实：`PlatformDriver::run` 是 `async fn`（`core/platform.rs`）；
  Linux 后端 `drive_loop` 内 `tray.spawn().await`（`core/platform/linux.rs`），
  经 ctx7 查 `ksni` 上游确认其 `spawn` 要求 Tokio runtime。
- `host-gpui` 靠 GPUI 执行器驱动，`host-egui` 靠专用线程 `pollster::block_on`。
  CPUI 无内置异步执行器，与 egui 处境相同。
- 结论（CPUI issue #111，2026-12-05 关闭为 not planned）：CPUI 不引入异步执行器，
  也不需要框架改动；卫星仓照 egui 方案自带专用线程跑 `driver.run()`，用
  `pollster::block_on` 驱动 ksni，事件经 `flume` + `Waker::wake()` 回主线程。
  `tray-host-cpui` 已按此实现，多一个常驻线程是既定成本。

### 3.2 图标转换约定

- `TrayIcon` 是三态模型（`core/icon.rs`）：多 scale 位图
 （`TrayIconImage{width, height, scale, rgba}` + `TrayIconBitmapBuilder` + `is_templated` 标记
  macOS 深浅色适配）与命名图标（`TrayIconName`，Linux 传 StatusNotifierItem 名、
  macOS 走 `NSImage::imageNamed`、Windows 不支持）。
- CPUI 现有入口只有单 scale `Bitmap::from_rgba(w, h, rgba) -> Option`
  （`cpui/crates/cpui/src/ui/image.rs`），失败静默 `None`，
  而 tray 侧 `TrayIconImage::new` 返回带明细的 `Result<TrayError>`。
- CPUI 侧需先明确：多 scale 取舍规则（只取 1x，还是按显示器 scale 选择）、
  `templated` 有无对应语义、`Named` 图标策略（是否支持主题名，把 Windows 不支持如实透出）、
  错误语义（静默 `None` 还是上抛）。实现大概率只是 host 侧一个
  `TrayIconBitmap -> Bitmap` 转换函数，但规则归 CPUI 图像语义所有，需先冻结。

### 3.3 快捷键名映射表

- `TrayAccelerator` 的 key 是框架原生命名（`"a"`、`"f1"`、`"space"`、`"left"`…），
  CPUI `KeyCode::Char` / `Key::Named` 需翻译，且 `Key` 是 `#[non_exhaustive]`，
  未来加键不能在这里编译爆炸。
- 结论（CPUI issue #113 → PR #214）：CPUI 以 `Shortcut::to_text` 作为唯一的按键名映射
  （`mod-...` + `f1`/`pageup`/`insert` 等规范名），不再维护文档表。该 API 在 0.1.3 之后
  合入 `dev`，尚未发布；因此 `tray-host-cpui` 暂时保留本地 `cpui_key_name` 表，
  等下一个 patch 发布后改为 `to_text` + 编辑命令/空白字符回退，避免提前复制规范名。
- 当前本地表继续复用 `global-hotkey/host-cpui` 已验证的 `hotkey_from_cpui` 与
  `cpui_key_name`：`ctrl/alt/shift/cmd` 映射到 `control/alt/shift/platform`，
  未知键回退注册期报错；Super 系与 CPUI 无法命名的键走 `from_str` 式直建逃生。

## 4. 明确不需要 CPUI 提供的清单（避免照搬 gpui）

- **`bind_menu` 不需要**：那是 GPUI 保留模式（`Entity` + `observe`）的产物；
  CPUI 即时模式在 `App::ui` 内按状态条件调用 `set_menu` 即可，无需框架新增订阅原语。
- **菜单加速器不需 `Keymap` 联动**：tray accelerator 只做显示，是否同时注册应用内快捷键
  由调用方在 CPUI `Keymap` 里另行决定，tray 侧不耦合。
- **`LeftClick` 语义 core 已定**：创建时固定（Linux `ksni::Tray::MENU_ON_ACTIVATE`
  注册时固定），`TrayOptionsBuilder::with_left_click` 照 `host-egui` 风格
  配 `with_on_activate(FnMut(&mut Ui))` 即可。

## 5. 动手顺序建议

1. CPUI 先拍板 3.1–3.3 三个约定（文档与语义决策，无需先写代码）；
2. 新建 `tray-host-cpui`：以 `host-egui` 的 `tray.rs` / `dispatch.rs` / `menu.rs` /
   `options.rs` 为骨架，把 `egui::Context` 换成 `&mut Ui` + `Waker` 桥接
   （抄 `global-hotkey/host-cpui/service.rs` 的 `set_waker` / `pump` / 锁外执行），
   把 `ItemCallback = FnMut()` 换成 `FnMut(&mut Ui)` + `ActionTrigger`，
   加速器经 3.3 映射表转换；
3. `core` 不动：`menu::resolve_menu` 校验、`runtime::RuntimeShared` 可用性状态机、
   `platform/` 三后端与 null 回退、`LeftClick` 创建时固定语义全部原样复用；
4. 注意 CPUI workspace `unsafe_code = "deny"`：移植 macOS `objc2` / Windows 相关
   FFI 时按 CPUI 惯例写局部 `// SAFETY:` 注释的 `unsafe` 块。

## 证据索引

- 被分析对象：`crates/tray/crates/{core,host-gpui,host-egui}`；
  host 对比关键文件：双方 `tray.rs`（驱动与泵送）、`dispatch.rs`（分发目标）、
  `menu.rs`（加速器与 handler 表）、`options.rs`（`LeftClick` 与激活回调）；
  core 关键文件：`backend.rs`（`TrayBackend` trait）、`runtime.rs`
  （`RuntimeShared`、`BackendSignal`、`PlatformDriver::run` 为 `async`）、
  `event.rs`（`TrayEvent`）、`icon.rs`（三态图标）、`menu.rs`（`resolve_menu`）、
  `platform.rs` + `platform/{linux,macos,windows,null}.rs`、Linux `drive_loop`
  （`platform/linux.rs`）。
- CPUI 基线（`~/code/cpui`，已发布 0.1.3）：`crates/cpui/src/app.rs`（`App::ui`、
  `Waker`）、`ui.rs`（`Ui::waker`）、`action.rs`（`Action`、`Ui::action`、`Ui::trigger`）、
  `input.rs`（`Shortcut`、`Mods`）、`ui/image.rs`（`Bitmap::from_rgba`），
  `ui/menu.rs`（`MenuItem::shortcut`、`MenuItem::action`）。
- 已落地的桥接范本：`crates/global-hotkey/crates/host-cpui/src/service.rs`
  （`set_waker`、`pump(&mut Ui)`、`ActionTrigger`、锁外执行）。
- 外部约束：经 ctx7 查 `ksni`（`/iovxw/ksni`）确认示例要求 Tokio runtime，
  与"CPUI 无内置执行器，需自带线程驱动 Linux 后端"的判断一致。
