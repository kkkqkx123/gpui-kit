# board2 Wayland 验证记录（RK3588 + weston）

## 任务订正（2026-12-05）

要验证的是 submodule（tray / global-hotkey / autostart 三个独立仓）的功能，
gpui-kit 本体假定可信，不测。本文件前半部分（hello_world 上板 + GPU 定位）
是为 submodule 验证准备的管线与环境结论，不是测试目标本身。

## 结论

- submodule 三个探针（tray_probe、hotkey_probe、autostart_demo）均为无窗程序，
  可在当前 weston 板上跑“降级路径”：hotkey 报不可用、tray 无 watcher 降级、
  autostart 只读检查。正向路径（X11 抓键、SNI 菜单、自启动执行）等 debian+xfce
  镜像。
- 附带结论（管线副产品）：gpui-kit 已能在板上编译运行并连上 weston；窗口打不开，
  根因在镜像侧 Mali Vulkan 驱动未编译 wayland WSI
  （`VK_KHR_wayland_surface` 缺席），与内核、GPUI 及本项目代码无关。story 另需
  gtk3，当前镜像也没有。GPU 问题不阻塞 submodule 验证。

## 环境

- 板：board2（`rk3588-buildroot`，6.1.118，Buildroot 2024.02），weston 14
  以 root 运行，socket `/run/wayland-0`，接 1080p 显示器（HDMI-A-2，后插）。
- 编译机：devs（x86_64），rust 1.100.1 + aarch64 target，linker 用
  EN588 buildroot 主机 gcc 13.3，sysroot 用其 staging（与板 glibc 2.41 同源）。
- 源码：`devs:/data/kkkqkx/gpui-kit-arm`（本仓库 rsync 导出副本，
  非 git 仓库）。以下两处修改只存在于该副本，标了 DO NOT SYNC BACK，
  真仓库未动：
  - 工作区 `gpui` 去默认特性（去掉 x11），`gpui_platform` 加回
    `multithreaded`；
  - `crates/kit` 默认特性去掉 `x11`（项目本身支持无 x11 构建）。
- 运行库：板镜像缺 `libvulkan.so.1`，从 rk3568 Debian 包临时借了一个放
  `/usr/lib`（2 个文件，测试用，不算修复）。

## 验证过程与证据

1. `hello_world` release/aarch64 一次编过（33M），NEEDED 只有
   freetype/xkbcommon/libc 等，无 X 依赖。
2. 上板运行连上 weston，建窗时报
   `No GPU adapter found that can configure the display surface`。
3. 开日志后看到只枚举出 Mali-G610/Gl，且 Vulkan 适配器缺席；
   补 loader 后 Vulkan 适配器出现，但两 backend 均为
   `no compatible surface formats`。
4. 自写最小 Vulkan probe（dlopen + 手写 ABI 声明，不依赖缺失的头文件）
   上板实测：`vkCreateInstance` 直接报缺扩展；loader debug 显示该 Mali
   ICD 只提供 display/headless 等扩展，没有 `VK_KHR_wayland_surface`。
5. 对照：weston 自身 EGL 正常，`weston-simple-egl` 可运行；Mali KMD 正常；
   compositor 协议（shm/dmabuf/xdg）齐全。故排除内核、合成器、应用三层。

## 镜像侧修复路径（未动手，待固件迭代确认）

- 打开 `BR2_PACKAGE_ROCKCHIP_MALI_HAS_VULKAN`（会自动选上
  `VULKAN_LOADER`），rockchip-mali 包会按 `vulkan-wayland-gbm` 平台重编
  blob，wayland WSI 即具备。改的是 en588 共享树配置，需与镜像负责人确认。
- story 上板另需 gtk3（板与 sysroot 均无），可与上面一起评估。
- weston 侧另有 `pageflip failed`（mirror 模式 + 无 atomic/modiifer 的
  legacy DRM，输出还是后插的），与本次根因无关，但桌面体验侧建议一并看。

## submodule 验证（board2 weston 轮，降级路径）

- 探针均为无窗程序，不需要 GPU：`tray_probe`（ksni 直连）、`hotkey_probe`
 （`--probe` 等退出码断言）、`autostart_demo hosts`（只读 parity）。
- 交叉编译：devs 上各 submodule 导出副本
 （`/data/kkkqkx/submod-{tray,global-hotkey,autostart}`， disposable，
  与 submodule git 状态无关），`arm-build-env.sh` 同一套（buildroot gcc +
  sysroot）。submodule 的 gpui 后端本就是 `default-features = false` 且无
  特性，不带 x11，无需改其 Cargo.toml。
- weston 板实测结果（2026-12-05，board2）：
  - `hotkey_probe --probe`：`available: false` +
    “unavailable registration failed as expected”，fail-fast 成立。
  - `tray_probe 10`（`dbus-run-session` 起 session bus）：
    “no StatusNotifierWatcher … ServiceUnknown”，规范降级信息完整，
    自行退出。
  - `autostart_demo hosts`：四宿主 parity 一致，全 Disabled，`hosts: OK`。
- 退出码注记：hotkey_probe 与 autostart_demo 在空闲 weston 上打印完结果
  后不退出（须 timeout 杀）。根因已定位到 GPUI 所用 calloop 0.14 的
  `run()`：入口把 stop 标志清零，而 `quit()` 只置位不唤醒；空闲会话无
  事件唤醒 loop，表现为 hang（tray_probe 用 async-io 定时泵，退出干净）。
  验证时改判输出、不判退出码；该行为建议反馈给 submodule 上游。
- xfce 轮（debian+xfce 镜像出来后）：X11 抓键 round-trip、SNI 菜单弹出与
  勾选、autostart 注册/注销/重登，按各 submodule docs 里的矩阵走。

## 待办

- 新固件出来后，GPU 路径用已删的 `hello_world` 方案重验（届时重编即可，
  工具链与 env 脚本都在）。
- board2 的 `/usr/lib/libvulkan.so.1*`（测试借放）待新固件自带 loader 后删掉。
- debian+xfce 构建已完成（2026-12-05）：devs 临时免密 sudo（已删）+
  原生 `sudo -E ./build.sh debian && ./build.sh updateimg`。三处坎：
  build.sh 无 TTY 下 `read -t 10` 秒死（副本加 `|| true`）；ustc 的
  bullseye-security 404（EOL，devs 副本 `configure` 关 security/updates）；
  root SHELL=zsh 导致裸 `chroot` 失败（副本显式 `/bin/bash`）。以上均为
  devs 副本改动，不回传。产出 `output/releases/DEBIAN/update.img`
  （3.8G，xfce4+lightdm，debug overlay），buildroot 版在
  `/data/kkkqkx/c588-buildroot-img-backup/` 未动。docker 方案已废弃
  （容器/镜像/日志全删，dockerd 已停，后续禁用 docker）。
