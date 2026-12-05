# CPUI 0.1.3 与 GPUI 0.3.15 子仓库同步方案

- 日期：2026-12-05
- 分支：`feat/compograph`
- 状态：已实施，等待按仓库应用 patch

## 1. 背景与版本结论

- **CPUI 最新版本是 0.1.3，不存在 0.2**。crates.io API、sparse index、镜像 index、
  GitHub tag/release、`main`/`dev` 的 `Cargo.toml` 和 cpui.io 均一致。
  因此本次按 0.1.3 升级；`cpui = "0.1.3"` 是 `^0.1.3`，不会漂到 0.2。
- CPUI issue #111 已关闭为 **not planned**：CPUI 不引入异步执行器，卫星仓自带
  专用线程 + `Waker` 是最终方案。tray 的 ksni 循环继续用 `pollster::block_on`。
- CPUI issue #113 由 PR #214 解决：新增 `Shortcut::to_text` 作为按键名唯一映射。
  该提交在 0.1.3 之后合入 `dev`，**尚未发布**，所以本次不重写 host-cpui 的
  `cpui_key_name` 表；等下一个 patch（预计 0.1.4）发布后再替换。
- 主项目已同步上游 GPUI：`gpui-pre =0.3.15`、`gpui-fast = 0.1.20`、
  `gpui-component = 0.12.0`。五个子仓库统一到同一基线。

## 2. 改动范围

| 仓库 | 改动 |
|---|---|
| `gui-autostart` | GPUI pin → 0.3.15 / 0.1.20；示例 `gpui-kit` → 0.12 |
| `gui-global-hotkey` | GPUI pin → 0.3.15 / 0.1.20；`cpui = "0.1.3"`；示例 → 0.12 |
| `gui-tray` | 子模块指针 `75c9235` → `a1b24c3`（含 `tray-host-cpui`）；GPUI pin → 0.3.15 / 0.1.20；`cpui = "0.1.3"`；示例 → 0.12 |
| `gpui-image` | GPUI pin → 0.3.15 / 0.1.20；`gpui-component` → 0.12.0；示例 → 0.12；刷新 `Cargo.lock` |
| `compograph` | GPUI pin → 0.3.15；`gpui-component` → 0.12.0；`cpui = "0.1.3"`；`show_graph` 从 `Ui::custom` 迁移到 `Ui::custom_area`；示例 → 0.12；刷新 `Cargo.lock` |
| 主仓库 | 本方案文档；子模块分析/CPUI 分析状态更新；`verify-submodules.sh` 增加三个 host-cpui 构建项 |

## 3. 关键实现

### 3.1 GPUI pin 对齐

所有子仓库根 `Cargo.toml` 与宿主保持一致：

```toml
gpui-kit-backend = { package = "gpui-pre", version = "=0.3.15", ... }
gpui-fast-backend = { package = "gpui-fast", version = "0.1.20", ... }
gpui-component = { version = "0.12.0", ... }   # gpui-image / compograph
```

compograph 的 `gpui = { package = "gpui-pre", ... }` 与
`gpui_platform = { package = "gpui-pre-platform", ... }` 同步到 `=0.3.15`。
示例 manifest 的 `gpui-kit = { version = "0.11", ... }` 全部改为 `0.12`。
`gpui-image` 与 `compograph` 刷新锁文件，GPUI 家族全部落到宿主锁定版本。

### 3.2 CPUI 0.1.3

`gui-global-hotkey`、`gui-tray`、`compograph` 的 workspace 依赖改为
`cpui = "0.1.3"`。`autostart-host-cpui` 不依赖 cpui，`gpui-image` 不涉及 cpui。

### 3.3 compograph 的 `custom_area` 迁移

0.1.3 将 `Ui::custom` / `CustomOptions` 标记为弃用（0.2 最早移除）。`show_graph`
改为：

```rust
ui.custom_area(tag, width, height)
    .revision(revision)
    .response()
```

这样既消除弃用警告，也让未来 0.2 升级不再需要改这一处。

### 3.4 tray 子模块

上游 `gui-tray` 的 `a1b24c3` 已包含 `crates/host-cpui`（专用线程 +
`pollster` + `Waker`，菜单加速器/分发改为 CPUI `Action`/`Shortcut`）。
超级项目 increase 到该提交后，`tools/verify-submodules.sh` 增加
`tray-host-cpui` 构建。

### 3.5 按键名映射的后续计划

`Shortcut::to_text` 发布后：

1. 用 `to_text()` 取代本地 `cpui_key_name` 的命名键部分；
2. `mod` 仍由宿主解析为 platform/control；
3. `SelectAll`/`Copy`/`Cut` 与空白字符在 `to_text` 返回 `None`，保留本地回退；
4. 增加 `Key::Insert`（同样在 0.1.3 之后才进入 CPUI）。

## 4. 验证

```bash
# 子仓库 pin 一致性
python3 script/check-submodule-pins.py

# host-cpui 编译
(cd crates/global-hotkey && cargo check -p global-hotkey-host-cpui)
(cd crates/tray && cargo check -p tray-host-cpui)
(cd crates/compograph && cargo check -p compograph-host-cpui)

# 完整矩阵（可选，较慢）
bash tools/verify-submodules.sh
```

结果：pin 检查通过；三个 host-cpui 在 cpui 0.1.3 下编译通过；compograph
不再产生 `Ui::custom` 弃用警告。

## 5. Patch 应用说明

patch 按仓库独立生成，基准提交如下：

| 仓库 | patch 基准 |
|---|---|
| 主仓库 `gpui-kit` | `c902fdd8` |
| `gui-autostart` | `a75d15d` |
| `gui-global-hotkey` | `de81f74` |
| `gui-tray` | `75c9235`（包含上游 `a1b24c3` 的 host-cpui 提交） |
| `gpui-image` | `dfbe568` |
| `compograph` | `6dab7c5` |

应用顺序：

1. 在五个子仓库分别 `git apply <name>.patch` 并提交；
2. 在主仓库应用 `gpui-kit.patch`；
3. 在主仓库执行 `git add crates/autostart crates/global-hotkey crates/tray
   crates/gpui-image crates/compograph`，把子仓库指针更新为你本地的新提交；
4. `git submodule status` 确认无 `+`/`-` 后提交主仓库。

主仓库 patch 只包含文档、脚本和 `crates/tray` 指向 `a1b24c3` 的 gitlink；
其余四个子仓库的指针需要第 3 步用你本地提交更新。
