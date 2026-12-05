# Linux 桌面端测试覆盖分析（c588 / en588 设备与源码）

对象：判断现有两台设备及其 SDK 源码能否覆盖本项目 Linux 桌面端测试需要；
已有什么桌面，还缺什么。结论先行：**GNOME、Xfce、Weston 三档已齐（源码层面），
LXQt 查无实据（rk3568-sdk 现状与 git 历史均无命中，见 §3），KDE/Plasma 是唯一缺口。**

红线（2026-12-05 订正）：c588 与 en588 设备树不同**不影响**桌面文件系统复用
（DTB/内核与 rootfs 分离打包）；真正的红线是**内核大版本**：c588 系 5.10.226，
en588 系 6.1.118。桌面 rootfs（含 Mali 用户态、固件、内核模块）不得跨大版本混用。
因此 en588（6.1）侧不作为测试源，最多借鉴其包选型；同版本复用源是 rk3568-sdk
（内核同为 5.10.226，见 §3）。

## 1. 内核与源码位置（devs 实查）

- c588 使用 `devs:/data/kkkqkx/rk3588_5.1_XDP`，内核目录为该树下 `kernel/`，
  版本 5.10.226。构建走 Buildroot，板级配置由 `device/rockchip/rk3588/`
  下 `rockchip_rk3588_ztl_cm588_defconfig` 决定 rootfs 形态。
- en588 使用 `devs:/data/kkkqkx/EN588-linux-6.1`，内核目录为该树下 `kernel-6.1/`，
  版本 6.1.118（另有旧 `kernel/` 目录残留，以 `kernel-6.1` 为准）。
  桌面形态走 Debian/Ubuntu 侧：`debian/ubuntu-build-service/`。
- devs 本机为 Ubuntu 18.04 无头服务器，无 `xsessions` / `wayland-sessions`，
  不能在本机跑桌面测试，只能出包烧板验证。

## 2. 项目 Linux 桌面端测试需要

按仓库现状（CI、组件文档与平台缺口方案）归纳，Linux 需要覆盖的不是“发行版”，
而是以下几条正交维度：

- 显示后端：GPUI 同时有 Wayland 与 X11 后端，需两种会话都跑到。
- WebView：Linux 仅支持 X11 或 XWayland，纯 Wayland 会话必须返回错误。
- 托盘：走会话 D-Bus 的 SNI 协议。KDE 原生承载；GNOME 需 AppIndicator 扩展，
  无扩展时注册失败且应用照常启动；Xfce 的 panel 原生支持 SNI。
- 全局热键：Linux 走 X11 抓键，纯 Wayland 无 XWayland 会话直接报不可用。
- 自启动：依赖识别 XDG autostart 的桌面环境。
- 真渲染测试（`crates/kit/tests/rendering.rs`）：Linux 下需要 WGPU 真渲染器，
  板上即 Mali G610 的实际显示通路（DRM 合成器或 X 下）必须能起 GL/Vulkan。

现有文档要求的人工矩阵是 Ubuntu GNOME/KDE × Wayland/X11；CI 本身跑
`ubuntu-latest`（GNOME Wayland），只覆盖编译与无头测试。

## 3. 已有什么（实查源码，非回忆）

| 桌面 | 位置 | 形态 | 状态 |
|---|---|---|---|
| GNOME（Ubuntu 22.04，6.1 系） | en588 已编好镜像 `GB-RK3588-ubuntu22.04-20261110-100123-gnome-opensource-EN.img`（7.2G）；`ubuntu-build-service/bookworm-gnome-arm64`（task-gnome-desktop + gdm3） | Wayland 默认，GDM 可切 Xorg | 仅作包选型参考，**不烧、不混用**（大版本红线） |
| GNOME（Ubuntu 20.04） | `rk3588_5.1_XDP/rootfs_rk3588_ubuntu20.04_gnome.img`（6.5G） | 遗留镜像 | 已有，仅作回退参考 |
| Xfce（5.10 系，本树自带） | `rk3588_5.1_XDP/debian/ubuntu-build-service/bullseye-xfce-arm64`（task-xfce-desktop + lightdm，Debian bullseye） | 默认 X11 | 本树直接出包，无需外取 |
| LXDE（6.1 系，不取用） | en588 `ubuntu-build-service/bookworm-lxde-arm64`（task-lxde-desktop） | 轻量 X11 | 因版本红线不取用 |
| Weston DRM | c588 当前 Buildroot defconfig 即 `gui/weston.config`（Wayland + weston DRM + demo/simple clients）；已验证 `BR2_PACKAGE_WESTON=y` 落盘 | 纯 Wayland kiosk，无 XWayland | 已有，随 c588 固件自带 |
| X11/openbox | `buildroot/configs/rockchip/gui/x11.config`（openbox + Xorg + xrandr/xterm） | 最小 X11 | 片段存在，当前 defconfig 未引用 |
| labwc | `buildroot/package/labwc` 包存在 | wlroots 合成器 | 仅有包，无片段引用 |

澄清三处记忆偏差：其一，LXQt 不在 rk3568-sdk 源码树内（`git log -S lxqt` 零提交），
但厂商 LXQt 整包确实存在：`devs:~/dcSDK/RK3568_Ubuntu/` 下 V1.84/V1.85
（`..._lxqt-ALL-A-AK-ADL-CM-E-Y-P-I.rar`，Ubuntu 20.04，RK3588 6.x 系命名，内核大版本未确认）。
直接从该整包取 fs 的尝试已放弃：包内为加密 RKFW update.img（afptool CRC 不过，
loader/uboot 区呈 ECB 加密特征），carve 成本过高；轻量 X11 需求仍由 Xfce 覆盖；
其二，LXDE 仅存在于 en588（6.1）侧，因版本红线不取用；其三，Buildroot 树内无
GNOME/Xfce/KDE 包（无 xfce、lxde、lxqt、gnome、mutter、plasma 相关包），c588 侧
出不了完整桌面环境，只能是 weston / openbox / lvgl 这一级。

外取已无必要：Xfce 由 5.1_XDP 本树 `debian/` 直接提供（bullseye 系，与 c588 内核同树），
出包仍以 c588 的 5.10 DTS（`ztl-rk3588-cm.dts`）与板级 defconfig 为准。rk3568-sdk（内核同为 5.10.226，
自带 valhall-g610 的 libmali x11-gbm 包）降级为备选参考源。

## 4. 覆盖关系

（submodule 验证视角：weston 轮跑降级路径，xfce 轮跑正向路径；
两轮分工与探针清单见 `docs/dev/BOARD2_WAYLAND_VERIFY.md`。）

- Wayland 主路径：GNOME Wayland 会话（5.10 系镜像编出后）覆盖；c588 weston 覆盖无 XWayland 的
  纯 Wayland 极端（WebView 报错、热键不可用、托盘无 watcher 三条降级路径正好
  在此验证）。
- X11 主路径：Xfce 镜像（rk3568-sdk 桌面文件系统 + c588 内核/DTS 出包）覆盖
  （X11 原生 + panel SNI + XDG autostart，一次补齐托盘/热键/自启动三项）；
  openbox 片段可作 c588 侧最小 X11，但无 panel，托盘验证仍需 Xfce。
- GNOME+扩展托盘：以实际编出的 5.10 系 GNOME 镜像为准，需确认是否预装 AppIndicator 扩展，
  有则覆盖 GNOME 托盘项，无则按“无 watcher 降级”处理并记录。en588 的 6.1 镜像不烧。
- KDE/Plasma：两套源码均无（包列表与 build-service 中零命中）。文档人工矩阵
  中的 KDE 一栏目前无板可跑，是唯一缺口。

## 5. 还需补充

1. 用 5.1_XDP 本树 `debian/` 为 c588 编出 Xfce 镜像（bullseye-xfce-arm64，配 c588 的 DTS 与板级 defconfig）：
   优先级最高，一次补上 X11 桌面、SNI 托盘、X11 热键、autostart 四项。编后烧板跑 story 与平台探针，
   确认 `XDG_SESSION_TYPE=x11` 下各项可用。
2. GNOME 镜像只确认包选型层面的两件事（以 c588 侧实际编出的 5.10 系镜像为准，
   不烧 en588 的 6.1 镜像）：GDM 是否可切换 Xorg 会话（同一镜像即得第二种后端），
   是否预装 AppIndicator 扩展（决定托盘项是“通过”还是“降级通过”）。
3. Mali 显示通路验证：在 weston（c588）与 GNOME-Wayland（5.10 系新镜像）下各跑一次
   真渲染测试，确认 G610 的 EGL/Vulkan 通路能起 GPUI 窗口；不通过则先记为
   板级风险，不改渲染代码。
4. KDE（可选）：如需补齐文档矩阵的 KDE 一栏，在 5.10 系上用 apt 追加
   Plasma（build-service 之外另起记录，不混入现有 flavor）；RK3588 上
   Plasma 较重，建议列为可选，不阻塞主线。
5. 不建议事项：不为 LXQt 另起移植（rk3568-sdk 现状与历史均无此物，Xfce 已覆盖轻量 X11）；
   不跨大版本混用 en588（6.1）的任何 rootfs/镜像；
   不在 Buildroot 树内造 GNOME/Xfce（上游包根本不存在）；Openbox 镜像按需再编，Xfce 优先。
