# gpui-kit Submodule 对 CPUI 的适用性分析

- 分析日期：2026-12-02（初版 2026-11-30；本次按落地现状重写）
- 分析对象：`~/code/gpui-kit` 的 5 个 git submodule 卫星 crate，评估其功能与实现方式能否适用于 CPUI。
- 方法：对两个仓库源码的静态分析；其中 autostart 与 global-hotkey 的 CPUI 适配已实际编码并编译验证（见第 1、2 节），其余仍为静态判断。成本判断依据是各 crate 与宿主运行时耦合点的数量与位置。

## 总览

gpui-kit 的 5 个 submodule 在功能上覆盖了 CPUI roadmap（`docs/roadmap.md` → "After 0.1.0 → Extensions"）中承诺的
*"native integration as optional crates: system menus, tray icons, notifications, global
shortcuts, single instance, deep links"* 以及 *"more image formats such as WebP"*，所以**功能适用性都很高**；
差异只在移植成本——取决于各 crate 与宿主运行时的耦合深度。自初版以来，五个卫星仓已统一为
「框架无关 core + 按宿主拆分的 host 适配层」结构（`core`、`host-gpui`、`host-egui`，部分已有 `host-cpui`），
GPUI 耦合因此只存在于各 `host-gpui` 内，core 均可直接复用。

| Submodule | 作用 | 现状结构 | 对 CPUI 适用性 | 状态 |
|---|---|---|---|---|
| `autostart` | 开机自启（macOS SMAppService / Windows 注册表 / Linux `.desktop`） | core + host-gpui/egui/cpui | ✅ 直接适用 | 已落地 `host-cpui` |
| `global-hotkey` | 全局快捷键（包装 tauri `global-hotkey` + X11 探测 + Wayland portal 回退） | core + host-gpui/egui/cpui | ✅ 适用，换桥接层即可 | 已落地 `host-cpui` |
| `tray` | 系统托盘（Linux ksni / macOS NSStatusItem / Windows tray-icon） | core + host-gpui/egui/cpui | ✅ 适用，改造面最大 | 已落地 `host-cpui` |
| `gpui-image` | 图片解码/处理/显示 | `image-core`（无框架依赖）+ 仍为 GPUI 专属的根包（bridge/component 以 feature 门控） | ⚠️ 核心层可直接复用，展示层重写 | 待接入 |
| `compograph` | 图可视化组件（6 个框架无关 `cg-*` + host-gpui/egui/cpui） | 仅 host 层依赖宿主；render 输出框架无关绘制命令 | ✅ 已落地 `host-cpui` | 已落地 `host-cpui` |

## CPUI 侧的相关事实（移植的落点）

- CPUI 是**即时模式 + CPU 软渲染**框架：每帧 `App::ui(&mut self, ui: &mut Ui)` 重建界面，经 `cpui-render` 光栅化，无 GPU 上下文。这与 GPUI 保留模式（`Entity`/`Context`/`EventEmitter`）是根本范式差异。
- CPUI **没有 GPUI 那样的全局 `App` 执行器**。跨线程刷新机制是 `cpui::Waker`（`crates/cpui/src/app.rs`，`Arc<dyn Fn() + Send + Sync>`，经 `Ui::waker()` 获取）：后台线程持有 Waker，`wake()` 请求重绘；事件数据经通道送回，在下一帧 `ui()` 中消费。已落地的两个 `host-cpui` 均沉淀为同一桥接模式：后台线程 → `flume` → `Waker::wake()` → 在 `App::ui` 顶部 `pump()`。
- CPUI **有 Action 系统**（`actions!`、`Keymap`、`Ui::action` / `Ui::trigger`，见 `crates/cpui/src/action.rs`），初版"CPUI 没有 Action 注册表"的说法已过时：全局热键的动作分发可经 `pump(ui)` 内 `ui.trigger(action)` 落到同一帧的 `ui.action(action)`。
- CPUI 已发布 0.1.3，`host-cpui` 类 crate 直接以版本依赖引用（`cpui = "0.1.3"`），不跨仓库 path 引用。0.2 尚未发布，`^0.1.3` 不会自动进入 0.2。已发布的图片入口仍只有 `Bitmap::from_rgba` / `from_png` / `from_jpeg`（feature `png`、`jpeg`，轻量 `png`/`zune-jpeg` 解码器）。
- CPUI 平台层已有部分系统能力（in-tree，非独立 crate）：剪贴板（Win32 / X11 / zenity-kdialog / JNI / web）、文件对话框、`menu_bar.rs` 窗口菜单栏。
- CPUI 的 workspace lint 为 `unsafe_code = "deny"`，FFI 需局部 `// SAFETY:` 注释的 unsafe 块；各卫星仓的 objc2/windows/x11rb FFI 代码移植时要做同样处理。
- 许可：gpui-kit 这批 crate 全部 Apache-2.0，CPUI 也是 Apache-2.0，直接移植代码合法（保留 NOTICE/署名）。

## 逐项依据

### 1. autostart — 已落地 `host-cpui`

- 位置：`crates/autostart`（独立仓库 `gui-autostart`），虚拟 workspace，成员 `crates/*`：`core`、`host-gpui`、`host-egui`、`host-cpui`。
- `core` 框架无关：注册数据与构建器校验、三平台后端（Linux XDG `.desktop`、macOS SMAppService/LaunchAgent、Windows Run 注册表）、`AutostartStatus` 判定；句柄为值语义，`Send + Sync`。纯净性由 `scripts/check-core-purity.sh` 保障（`cargo tree` 扫查 core 依赖树中的框架 crate）。
- 各 host 均为薄转发层（持有 core + 创建线程 `ThreadId` 校验，`Autostart` 非 `Send`）：`host-gpui` 额外保留 `&mut gpui::App` 形参与 `gpui-kit`/`gpui-fast` 双 feature 互斥门控；`host-egui` 与 `host-cpui` 无框架类型依赖（autostart 无逐帧工作、无需 Waker 唤醒），差异仅在文档指明的宿主主线程。
- 初版所说的名义耦合（`_cx: &mut gpui::App` 形参未用、双 feature 机制）已随 core/host 拆分消除：core 侧两者皆无。

### 2. global-hotkey — 已落地 `host-cpui`

- 位置：`crates/global-hotkey`（独立仓库 `gui-global-hotkey`），成员 `core`、`host-gpui`、`host-egui`、`host-cpui`。
- OS 侧与框架无关，原样保留：跨平台 tauri `global-hotkey` 包装（Windows/macOS/Linux-X11 + no-op 回退）、`x11rb` 前置探测使纯 Wayland 会话干净降级为 `is_available() == false`、Linux Wayland portal（XDG GlobalShortcuts）回退路径；backend 持有主线程原生句柄而刻意非 `Send`。
- `host-cpui`（依赖已发布的 `cpui = "0.1.3"`）把 `host-gpui` 的桥接任务（`cx.spawn` + `AsyncApp::update`）换成 CPUI 模式：后端事件线程 → `flume` → `Waker::wake()` → `GlobalHotkey::pump(&mut Ui)` 在帧顶 drain。分发保持"锁内只取快照、用户代码锁外执行"，提供动作形（`on_hotkey` 经 `ui.trigger`）与回调形（`on_hotkey_with`，`Pressed`/`Released` 均可）；`hotkey_from_cpui` 把 CPUI `Shortcut`（`ctrl/alt/shift/cmd` → control/alt/shift/platform，`cmd` 即平台修饰键）译为 core `HotKey`，Super 系抓键与 CPUI 无法命名的键用 `HotKey::from_str` 直建。进程级单例（上游事件处理器为进程全局 `OnceCell`，只能安装一次）与懒惰可用性重探行为与 `host-gpui` 一致。
- CPUI roadmap 明确列了 "global shortcuts"，这是直接命中项；实现已有单测覆盖（修饰键映射、命名键、 Vaughn 边沿分发规则）并通过编译验证。

### 3. tray — 已落地 `host-cpui`

- 位置：`crates/tray`（独立仓库 `gui-tray`），成员 `core`、`host-gpui`、`host-egui`、`host-cpui`。平台后端：Linux `ksni`（D-Bus StatusNotifierItem）、macOS `NSStatusItem`、Windows `tray-icon`，外加 null 兜底——「backend trait + 平台模块 + null 回退 + 可用性探测」结构是各 host 共享的模板。
- 上游 `gui-tray` 的 `crates/host-cpui` 已随 `a1b24c3` 落地，桥接沿用 hotkey 已验证模式：
  1. 驱动：`host-cpui/src/tray.rs` 用专用线程 `pollster::block_on(driver.run())`，后台事件经 `flume` 回传，`Waker::wake()` 请求重绘，`pump` 在 `App::ui` 帧顶 drain。
  2. 菜单与分发：`host-cpui/src/menu.rs` 把 `cpui::Shortcut` 译成 `TrayAccelerator`，`dispatch.rs` 按 id 注册回调/动作，`ui.trigger(action)` 落到同一帧的 `ui.action(action)`。
  3. 异步方案已冻结：CPUI issue #111 明确不引入执行器，卫星仓自带线程是官方推荐方案（见 `docs/plan/cpui-0.1.3-gpui-0.3.15-submodule-sync.md`）。
- macOS 的 NSStatusItem 要求主线程创建；CPUI 的 `cpui::run` 循环就在主线程，此约束可满足。
- CPUI roadmap 明确列了 "tray icons"、"system menus"。

### 4. gpui-image — 一半直接可用，待接入

- 位置：`crates/gpui-image`（独立仓库 `gpui-image`）。`crates/image-core`（`gpui-image-core`）**明确无框架依赖**，基于 `image` 0.25，提供 decode / encode / resize / crop / rotate / flip / filter（blur、unsharp、brightness、contrast、hue_rotate）/ thumbnail / auto_orient，格式 feature 化（png、jpeg、gif、webp、bmp，可选 tiff、avif）；根包仍为 GPUI 专属（`bridge` 面向 GPUI `ImageSource`/`ImageCache`，`component` 为 gpui-component 风格 `Image`/`ImageFallback`，以 `gpui-kit`/`gpui-fast`/`component` feature 门控）。
- CPUI 侧对应做法：直接依赖已发布的 `image-core`（或 vendor 同名无依赖模块）做解码，封装为 `Bitmap::from_rgba`/`from_png`/`from_jpeg` 的扩展，展示层按 CPUI widget 惯例重写。与 roadmap 的 *"more image formats such as WebP"* 正中需求。
- **权衡**：CPUI 刻意用轻量的 `png`/`zune-jpeg` 而非 `image` 全家桶（符合其 "small, light on memory" 设计约束）。引入 image-core 等于引入 `image` 依赖树；可按 CPUI 的 feature 模式把格式逐项 feature 化、默认只开需要的格式来缓解。

### 5. compograph — 内核已框架无关，已落地 `host-cpui`

- 位置：`crates/compograph`（独立 workspace，6 个 `cg-*` crate + `host-gpui`/`host-egui`/`host-cpui`）。纠正初版的误判：**全部 6 个 `cg-*` crate 都不依赖 gpui**（`Cargo.toml` 无 gpui 依赖；源码中的 gpui 字样均为文档注释，指明宿主侧对应物）。初版所说的“`binding.rs`/`events.rs` 用 `Entity`/`EventEmitter`”与“`cg-render` 是 GPUI element”均已过时——响应式订阅（`LayoutDriver`）与 canvas element 都在 `host-gpui`（`driver.rs`、`canvas.rs`），`cg-layout` 只留纯引擎 trait，`cg-interact` 的 handler 刻意避开宿主事件类型以便单测。
- 关键资产是 `cg-render` 预留的宿主无关接缝：`commands.rs::emit_paint` 把已解算的 plan 转为扁平的框架无关 `PaintCommand` 缓冲，`host-gpui/src/canvas.rs` 头部明确写道——另一 host 适配器可把同一缓冲翻译到自己的图元上。另有自带 CPU 光栅器（`raster.rs` 输出扁平 RGB，可直灌 `Bitmap::from_rgba` 做捷径）、`RetainedCache`（按结构/位置/样式三版本增量刷新）、PNG 导出。
- 因此 CPUI 移植**不是渲染层重写**，而是新增 `host-cpui`（已落地，`crates/host-cpui`，依赖已发布的 `cpui = "0.1.3"`，对照 `host-egui` 的体量）：把 `PaintCommand` 缓冲翻译到 `cpui_render::Frame`（`Quad`→rect/rounded、`Outline`/`Curve`→`Stroke::Line` 段，曲线经内核共享采样器展平、`Triangles`/`Polygon`→`polygon`、`Text`→居中 `text` + 测量定宽的 plate；渐变取首色，与 egui 版同策略）、`LayoutDriver` 照 `host-egui` 原样同步跑引擎（无订阅无任务，调用方在 mutation 后 `run`）、输入经 `collect_inputs`（移动/按下 + Shift 加选/释放/滚轮缩放/Escape 取消）喂给 `apply_input`、主题经 `from_theme` 映射、绘制经 `show_graph`（`Ui::custom_area` + revision）与 `App::paint` 中的 `paint_graph` 配对。成本为**低**，而非初版判定的高。

## 落地状态

1. ✅ `autostart-host-cpui`：已落地（core 直用 + 薄 host，无 cpui 依赖）。
2. ✅ `global-hotkey-host-cpui`：已落地（重写桥接层为 Waker + `pump`，OS 侧原样保留，依赖 `cpui = "0.1.3"`）。
3. 图片格式扩展：接入 `image-core`，补 WebP/GIF/BMP，命中 roadmap 的 "more image formats such as WebP"。
4. ✅ `tray-host-cpui`：已落地（上游 `gui-tray` `a1b24c3`；Linux ksni 由专用线程 + `pollster` 驱动，菜单加速器与分发改为 CPUI `Action`/`Shortcut`，依赖 `cpui = "0.1.3"`）。
5. ✅ `compograph-host-cpui`：已落地（`PaintCommand`→`Frame` 翻译 + 同步布局驱动 + `cg-interact` 输入 + 主题映射；`cargo check/test/clippy` 均通过）。
6. roadmap 中尚未被 gpui-kit submodule 覆盖的 notifications、single instance、deep links，可按已验证的「backend trait + null 回退 + Waker 桥接（后台线程 → `flume` → `Waker::wake()` → 帧顶 `pump`）」模式新建。

## 证据索引

- submodule 清单：`.gitmodules`（compograph / autostart / tray / global-hotkey / gpui-image）。
- 结构证据（均为拆分后路径）：
  - `crates/autostart/crates/{core,host-gpui,host-egui,host-cpui}` + `scripts/check-core-purity.sh`。
  - `crates/global-hotkey/crates/{core,host-gpui,host-egui,host-cpui}` + `scripts/check-core-purity.sh`；`host-cpui` 依赖 `cpui = "0.1.3"`。
  - `crates/tray/crates/{core,host-gpui,host-egui,host-cpui}`；`host-gpui/src/tray.rs` 的 `cx.spawn` 驱动/泵送任务，`dispatch.rs` 的 `AsyncApp` 分发；`host-cpui` 走专用线程 + `pollster` + `Waker`。
  - `crates/gpui-image/crates/image-core`（无框架依赖）与仍为 GPUI 专属的根包（`gpui-kit`/`gpui-fast`/`component` feature）。
  - `crates/compograph/crates/cg-{types,geometry,interact,graph,layout,render}` + `host-gpui`/`host-egui`/`host-cpui`（`host-cpui` 依赖 `cpui = "0.1.3"`）.
- CPUI 证据（`~/code/cpui`，已发布 0.1.3）：
  - `crates/cpui/src/lib.rs`：即时模式总览、Waker 用法。
  - `crates/cpui/src/app.rs`：`Waker(Arc<dyn Fn() + Send + Sync>)`。
  - `crates/cpui/src/action.rs`：`Action` trait、`Keymap`、`Ui::trigger` / `Ui::action`。
  - `crates/cpui/src/ui.rs`：`Ui::waker()`。
  - `docs/roadmap.md`：Extensions 一节（system menus、tray icons、notifications、global shortcuts、single instance、deep links）与 "more image formats such as WebP"。

> autostart 与 global-hotkey 的 CPUI 适配已实际编译验证；其余移植成本分级为工程判断，后续动手时以实际编译验证为准。
