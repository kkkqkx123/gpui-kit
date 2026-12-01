# Windows 同步与 pwsh 使用指南

本机是 WSL，`Windows` 宿主机盘经 `/mnt` 直接可见（`D:\code\gpui-kit` 即
`/mnt/d/code/gpui-kit`），`Windows` 命令经 `pwsh.exe` 下发。文件同步、
`cargo` 编译检查都可在 WSL 侧完成；需要桌面会话的验证（托盘落位、
`explorer` 重启、登录项批准）仍由人工在图形会话里跑。

## pwsh 使用

前置已做：`~/.zshrc` 修复了引号内不展开的 `~`、去重，并把
`PowerShell/7`、`Windows/System32`、`Windows` 三个目录追加到 `PATH`
尾部（不遮挡 Linux 同名工具）。新开 `zsh` 后 `command -v pwsh.exe`
应有输出。

```bash
# 非交互：单条命令（外层双引号、内层单引号，防 zsh 展开）
pwsh.exe -NoProfile -Command "Write-Output PWSH_OK"

# 交互式 shell
pwsh.exe
```

路径换算：`wslpath` 双向转换，写脚本时用它拼路径。

```bash
wslpath -w /mnt/d/code/gpui-kit   # → D:\code\gpui-kit
wshpath() { wslpath -w "$1"; }
```

注意事项：

- `Windows` 侧的 `cargo` 必须在 `Windows` 路径下运行（先 `cd D:\...`），
  不要在 `/mnt/d` 下跑 `Windows` cargo（跨文件系统慢且文件锁行为不同）；
  WSL 侧只负责文件同步。
- 取退出码看 `$LASTEXITCODE`，命令分隔用 `;`，输出中文保持 UTF8。
- `Windows` 用户的 `cargo` 镜像配置在 `$env:USERPROFILE\.cargo\config.toml`，
  与 WSL 侧无关；`localhost` 代理不要抄过去。
- `.ps1` 脚本如被执行策略拦截，优先用 `pwsh.exe -Command` 单行代替。

## 同步

传输包格式与 `devs-sync.md` 一致（`tar.zst` + `BUILD_INFO`，
`target/.git/node_modules` 永不传输，`Cargo.lock` 必须进包，子模块以包内
检出为准）。当前包：`~/sync-pkgs/gpui-kit-src-<sha>.tar.zst` 及同名
`BUILD_INFO-<sha>.txt`（HEAD、日期、工具链版本、子模块状态）。

```bash
# Linux 侧打包
sha=$(git -C ~/code/gpui-kit rev-parse --short HEAD)
cd ~/code
tar --zstd -cf ~/sync-pkgs/gpui-kit-src-${sha}.tar.zst \
  --exclude='*/target' --exclude='*/.git' --exclude='*/node_modules' gpui-kit
```

WSL 侧直接解到目标位（等价于在 Windows 侧解压，`bsdtar` 支持
`--strip-components`）：

```bash
tar -xf ~/sync-pkgs/gpui-kit-src-<sha>.tar.zst -C /mnt/d/code/gpui-kit --strip-components=1
rm -f "/mnt/d/code/gpui-kit/crates/tray/docs/archive/linux-wayland-limitations.md"
```

覆盖解压不删除远端多余文件：改名或删除源文件后须手动清理，否则旧文件
仍会参与编译（上例即改名残留）。核对时用 `tar -tf … | wc -l` 对
`BUILD_INFO` 的文件数。

## 镜像（首次 `cargo` 下载之前，Windows 侧执行）

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.cargo" | Out-Null
@'
[source.crates-io]
replace-with = 'rsproxy-sparse'

[source.rsproxy]
registry = "https://rsproxy.cn/crates.io-index"

[source.rsproxy-sparse]
registry = "sparse+https://rsproxy.cn/index/"

[registries.rsproxy]
index = "https://rsproxy.cn/crates.io-index"
'@ | Set-Content "$env:USERPROFILE\.cargo\config.toml" -Encoding UTF8
setx RUSTUP_DIST_SERVER "https://rsproxy.cn" | Out-Null
setx RUSTUP_UPDATE_ROOT "https://rsproxy.cn/rustup" | Out-Null
```

也可在 WSL 侧一次性下发（注意内层单引号）。

## 编译检查与构建

`autostart` 与 `tray` 是独立嵌套 workspace。WSL 侧经 `pwsh` 下发，
一次跑完：

```bash
pwsh.exe -NoProfile -Command "cd D:\code\gpui-kit\crates\autostart; cargo test -p autostart-core; cargo check -p autostart_demo; cd D:\code\gpui-kit\crates\tray; cargo check -p tray-core -p tray_probe -p tray-gpui-examples"
```

## 会话验证（图形会话内人工运行）

```powershell
cd D:\code\gpui-kit\crates\autostart
cargo run -p autostart_demo -- probe
cargo run -p autostart_demo -- verify
cd D:\code\gpui-kit\crates\tray
cargo run -p tray_probe
cargo run -p tray-gpui-examples --bin tray_matrix -- events
```

异常先核对 `BUILD_INFO-<sha>.txt` 中的本地 HEAD、子模块状态与 GPUI pin。
