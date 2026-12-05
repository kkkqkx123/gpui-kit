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

## 已知异常（非本次目标，详见 `docs/issue/gpui-linux-idle-quit-hang.md`）

- hotkey/autostart 探针在空闲会话上 `cx.quit()` 后事件循环不退出。
  已定位到 GPUI 所用 calloop 的 stop/wakeup 语义，与 weston 无关。
  详情与复现见 `docs/issue/gpui-linux-idle-quit-hang.md`。
- 同板 GPU 路径另有独立结论：Mali Vulkan blob 缺
  `VK_KHR_wayland_surface`，见 dev 文档镜像侧章节。
