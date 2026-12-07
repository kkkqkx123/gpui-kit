# board2 weston 轮 submodule 验证报告（2026-12-05，冻结存档）

后续 xfce 轮、正向路径验证以此为基线。本报告只记录事实与可复现步骤，
分析过程见 `docs/dev/BOARD2_WAYLAND_VERIFY.md`（工作日志，结论以本存档为准）。

## 目标

tray / global-hotkey / autostart 三个 submodule 在 RK3588 + weston 纯
Wayland 环境下的降级路径。gpui-kit 本体假定可信，不测。

## 环境

- 板：board2，Buildroot 2024.02/aarch64，内核 6.1.118，weston 14，
  socket `/run/wayland-0`，无 X server，无 SNI host，有 system bus、
  无 session bus（`dbus-run-session` 可起）。
- 编译：devs，rust 1.100.1 + aarch64 target，buildroot 主机 gcc 13.3 +
  en588 staging sysroot。源码为各 submodule 导出副本
  （`/data/kkkqkx/submod-{tray,global-hotkey,autostart}`），无改动。
  产物均为 release/aarch64、无窗程序，不需要 GPU。

## 结果

- `hotkey_probe --probe`：打印 `available: false` 与
  “unavailable registration failed as expected”。fail-fast 成立。
  进程打印完后不退出（见下），须 `timeout` 包裹后判输出。
- `tray_probe 10`（`dbus-run-session --` 起 session bus）：打印
  “no StatusNotifierWatcher … ServiceUnknown” 规范降级信息后自行退出。
- `autostart_demo hosts`：四宿主 parity 一致，全 Disabled，`hosts: OK`。
  进程同样打印完不退出，须 `timeout` 包裹。

## debian+xfce 镜像（2026-12-05，c588 5.10 树本树构建）

- `output/releases/DEBIAN/update.img`（3.8G）：bullseye arm64 +
  xfce4/lightdm，base tarball 612M 经 live-build（security/updates 关）
  一次成型，`mk-rootfs` chroot 装包正常。
- 待上板：刷机后跑 xfce 轮正向验证（X11 抓键、SNI 菜单、自启动执行）。

## xfce 轮正向验证（2026-12-07，c588 自构建 debian+xfce，linaro 会话）

探针为板上原生编译（buildroot sysroot glibc 2.39 与板上 2.31 不兼容，
改本机编译；rust 1.100.1 + rsproxy 镜像源）。以 linaro 身份、DISPLAY=:0
运行：

- hotkey：`--probe` available:true + register round trip ok；`--register`
  经 xdotool 真实按键触发（f9 与 ctrl+alt+g 均收到 Pressed/Released），
  干净退出 RC=0；`--list/--stress/--conflict/--recheck/--unregister`
  输出全对。X11 抓键正向成立。egui host 另行直驱验证（无窗 pump）：
  F9 Pressed+Released 收到，RC=0。cpui host 未跑运行时（需完整 cpui
  应用），其 pump 胶水与 egui 同构（caller 驱动、无 spawn），静态确认
  无同类 drop 问题。
- tray：SNI watcher 接受并列出探针项（与 blueman 并列），Menu 对象暴露，
  `Activate`/`SecondaryActivate` 经 D-Bus 直调后探针收到事件，干净退出。
  egui host 另行直驱验证（无窗 `Context::default` + pump）：Menu 行为注册
  可见、`SecondaryActivate` 触发回调；Dispatch 行为暴露完整接口、
  `Activate` 触发回调。Menu 项无 `Activate` 方法是 ksni 0.3.8 的设计
  （`MenuOnlyStatusNotifierItem`），不是 bug。
  注：中途曾误判 Dispatch 注册卡死，实为测试 harness 收到首个
  `AvailabilityChanged` 事件就提前退出、连接释放所致；跑满全程后正常。
- autostart：`hosts` 四宿主 parity OK；`verify`（enable → .desktop 落盘 →
  disable → 清理）OK。
- GPU 窗口类 demo 仍不可跑（2026-12-07 本机验证结论）：Mali Vulkan blob
  有 swapchain 但无任何 WSI surface 扩展（xlib/xcb/wayland 全缺）；
  lavapipe 有全套 WSI 但 Mesa 20.3.5 的 `max_color_attachments=2` 不满足
  wgpu 30 默认要的 8，device 建不出；GLX 通（llvmpipe）但 GPUI 不走 GL
  路径。CPU 回退与硬件直通在此镜像上双双走不通，待新固件（WSI blob）
  或新 Mesa。submodule 验证本身不需要 GPU，不受影响。

## submodule 侧 bug（已定位，未回传，等上游决策）

- global-hotkey host-gpui 的 bridge 任务出生即死：`service.rs` 用
  `let _bridge_task = cx.spawn(...)` 直接 drop，而 async-task 的 Drop
  即 `set_canceled`。后果：OS 事件进 forward 后全堆在 flume 里，回调永不
  触发（全平台，非 Linux 特有；tray 的 `_tasks` 存下来了，autostart 无
  bridge，均不受影响）。修复：`.detach()`，板上已验证通过。
  本地 submodule 检出未动，修复只在板上 disposable 副本；后已同步到本地
（`crates/global-hotkey/crates/host-gpui/src/service.rs`，diff 逐字一致）。

2026-12-07 全仓复核 `cx.spawn`/executor.spawn 去向：text/state、inspector、
data_table 等早先怀疑点经逐行确认均为存 struct/return/detach，無一遗漏；
唯一真实的 drop-Task bug 就是本节这一处。
- `--probe` 在 bridge 修复后依然 hang（RC=137），证实 hang 是 GPUI 侧
  quit 机制问题，与 bridge 无关，见 `docs/issue/`。

## 已知异常（非本次目标，详见 `docs/issue/gpui-linux-idle-quit-hang.md`）

- hotkey/autostart 探针在空闲会话上 `cx.quit()` 后事件循环不退出
  （状态：未解决）。已定位到 GPUI 所用 calloop 的 stop/wakeup 语义，
  与 weston 无关（c588 debian+xfce 复现，且 bridge 修复后 `--probe`
  照样 hang，证实独立）。修要动上游；当前验证改判输出、不判退出码。
  详情与复现见 `docs/issue/gpui-linux-idle-quit-hang.md`。
- GPU 窗口路径（状态：未解决，待新固件）。Mali blob 有 swapchain 但
  无任何 WSI surface 扩展（xlib/xcb/wayland 全缺，不止 wayland）；
  lavapipe 有全套 WSI 但 Mesa 20.3.5 的 `max_color_attachments=2` 不满足
  wgpu 30 默认要的 8。见本文 xfce 轮 GPU 小节与 dev 文档镜像侧章节。
