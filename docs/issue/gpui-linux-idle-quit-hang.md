# GPUI Linux 空闲会话 quit 不退出事件循环

## 现象

无窗 GPUI 程序（submodule 的 `hotkey_probe --probe`、`autostart_demo hosts`）
在空闲会话上：业务逻辑全部执行完毕并打印结果，`cx.quit()` 已调用，
但进程不退出，主线程永久停在 epoll 等待。`tray_probe`
（async-io 定时泵，不走 GPUI loop）退出干净，可排除环境因素。
2026-12-07 在 c588 debian+xfce 上复现（与合成器无关）。

## 机制

GPUI Linux 后端的 `quit()` 只置位 calloop 的 stop 标志，不唤醒等待中
的循环；且 `run()` 入口会把该标志清零。于是两种情形都退不出：quit
发生在 run 之前，被清零抹掉；quit 发生在 run 之中，空闲会话无任何
事件唤醒循环，标志永不被检查。有窗口、有事件流的正常应用不受影响，
只在空闲无窗场景（正是探针的形态）复现。

## 证据链

- 板上 `wchan`：主线程 `do_epoll_wait`，quit 调用后仍在循环内。
- `gpui-pre-linux` 的 `run()` 先执行启动闭包（含 probe 逻辑与 quit），
  之后才进入 `event_loop.run()`；`quit()` 仅调用 signal 的 stop，
  无配套唤醒。
- 所用 calloop 版本的 `run()` 入口重置 stop 标志，`stop()` 本体不唤醒，
  唤醒是独立的 `wakeup()` 方法。

## 影响

submodule 探针的退出码契约（0/1/2 断言）在空闲 Wayland 会话上不成立，
只能 `timeout` 包裹后改判输出。CI 的 X11/xvfb 环境因事件不断可能掩盖
此问题。

## 建议

- 短期（探针侧）：`--probe`/`--list`/`hosts` 这类一次性模式在 quit 后
  补一次唤醒，或给 run 循环加超时兜底。
- 长期（GPUI 侧）：`quit()` 内联一次唤醒；或 `run()` 入口不再无条件
  清零已置位的 stop。
