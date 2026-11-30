# devs 服务器同步与远程编译指南

本地全量编译耗时高；devs（`ssh devs`）持有暖构建缓存，也是基准测试执行机。
日常改代码后按需同步，编译、测试与基准放到 devs 跑。devs 无外网，`Cargo.lock` 必须随包传输。

## 目标位置

- 同步包：`/data/kkkqkx/gpui-kit/`
- 代码解压：`/data/kkkqkx/gpui-kit/repo/`（覆盖式，非 git 工作副本）
- 日志：`/data/kkkqkx/gpui-kit/` 下按 `build-<主题>.log`、`bench-<主题>.log` 命名

## 传输方式

| 场景 | 方式 |
| --- | --- |
| 数个文件的改动 | `scp` 直接覆盖远端对应路径 |
| 多文件、重构、首次同步、子模块升级 | `tar.zst` 打包 + `scp` + 远端覆盖解压 |

`target/`、`node_modules`、构建产物永不传输；不使用校验和，靠包内文件数与解压体积抽查。

打包以仓库父目录为基准，排除 `*/target`、`*/.git`、`*/node_modules`、前端构建输出、缓存与临时文件；
根与各子模块 workspace 的 `Cargo.lock` 必须进包。随包附一份构建信息：本地 HEAD、日期、
工具链版本、根仓库与子模块状态（`git submodule status`）。

## 同步操作

```bash
sha=$(git -C ~/code/gpui-kit rev-parse --short HEAD)
cd ~/code
tar --zstd -cf ~/sync-pkgs/gpui-kit-src-${sha}.tar.zst \
  --exclude='*/target' --exclude='*/.git' --exclude='*/node_modules' <其他排除项> gpui-kit
# 生成 BUILD_INFO.txt 后一并传输
scp ~/sync-pkgs/gpui-kit-src-${sha}.* devs:/data/kkkqkx/gpui-kit/
```

devs 的 GNU tar 为 1.29，不支持 `--zstd`，需经 `zstd -dc` 管道解压：

```bash
ssh devs "cd /data/kkkqkx/gpui-kit \
  && zstd -dc gpui-kit-src-${sha}.tar.zst | tar -xf - -C repo --strip-components=1 \
  && echo FILES=\$(zstd -dc gpui-kit-src-${sha}.tar.zst | tar -tf - | wc -l) && du -sh repo"
```

小改动直接传单文件：

```bash
scp <仓库相对路径> devs:/data/kkkqkx/gpui-kit/repo/<仓库相对路径>
```

## 远程编译、测试与基准

devs 的 cargo 不在默认 PATH，先导出；后台运行并把日志落盘：

```bash
ssh devs "export PATH=\$HOME/.cargo/bin:\$PATH && cd /data/kkkqkx/gpui-kit/repo \
  && nohup cargo check -p <包名> > ../build-<主题>.log 2>&1 </dev/null &"
```

- 根 workspace 默认成员是 `crates/story`，其他目标需显式 `-p`。
- compograph 是独立嵌套 workspace，其 crate 与基准需要在 `repo/crates/compograph` 下运行：
  `cargo test -p <包名>`、`cargo bench -p <包名> --bench <名称>`。
- 基准输出为机器可读文本，结果留在 devs；需要时再取回。

## 反向取回

```bash
scp devs:/data/kkkqkx/gpui-kit/<日志名> ./<本地目录>/
```

## 注意事项

- 覆盖解压不删除远端多余文件：改名或删除源文件后须手动清理，否则旧文件仍会参与编译。
  基准结论建议在空目录全新解压后复核。
- 子模块以包内 checkout 为准；升级子模块后必须走全量压缩包，devs 无法执行 `git submodule update`。
- 非高峰时段传大包；单包超过约 2GB 改用 `rsync --partial --append-verify`。
- 编译异常先核对 `BUILD_INFO.txt` 中的本地 HEAD、子模块状态与 GPUI pin。
