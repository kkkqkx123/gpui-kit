# Worktree 分工与上游同步指南

`main` 是上游（`longbridge/gpui-kit`）的纯镜像，只负责与上游同步；日常开发在
`feat/compograph` 上进行，子模块只存在于该分支。在同一个工作区来回切换分支时，
Git 无法删除非空的子模块目录（`unable to rmdir`），残留目录会让 `main` 的工作区
看起来有未跟踪文件；而 `feat` 与 `main` 之间的 diff 显示子模块被删除是正常的
镜像结果——子模块在 `main` 中从未存在，并不存在真的删除提交。

为此两个分支各占一个 linked worktree，互不切换。

## 布局

| 工作区 | 分支 | 用途 |
| --- | --- | --- |
| 仓库根目录 | `feat/compograph` | 日常开发，子模块在此初始化 |
| `.worktrees/main` | `main` | 与上游同步的纯镜像，不碰子模块 |

`.worktrees` 已在 `.gitignore` 中忽略，根工作区不会因为嵌套工作区变脏。

## 一次性设置

在仓库根目录执行：

```bash
git worktree add .worktrees/main main
git submodule update --init   # 只在根工作区（feat 分支）执行
```

重建失败且提示分支已被占用时，先执行 `git worktree list` 确认占用位置，
不要 `git switch main` 到根工作区解决。

## 日常开发

- 所有开发、构建和子模块更新都在根工作区（`feat/compograph`）进行，
  子模块升级沿用既有方式：子模块仓库内提交后回根仓库提交新的 gitlink。
- 调用 `git submodule update --init` 只在根工作区执行。`main` 工作区没有
  `.gitmodules`，在那里初始化子模块没有意义，也不要把子模块目录拷过去。

## 同步 `main` 到上游

在 `main` 工作区内操作（不要把这组命令换到根工作区执行）：

```bash
cd .worktrees/main
git fetch upstream
git merge --ff-only upstream/main
git push origin main
```

要点：

- 只允许快进。`--ff-only` 失败说明本地 `main` 已偏离上游，先查明偏离来源，
  不要在 `main` 上 merge、rebase 或补提交把偏离"修平"。
- `main` 上不提交任何本地改动，包括 `.gitignore`、workspace exclude、
  或"删除子模块"一类的记录——这正是要避免的循环：每提交一次，
  下一次上游同步就多一次需要消除的偏离。
- 同步前后 `git diff upstream/main HEAD` 应当为空。

## 把上游更新并入开发分支

`main` 同步完成后，在根工作区把上游并入 `feat/compograph`：

```bash
git fetch upstream
git merge upstream/main
git submodule update --init
```

合并发生在开发分支上，子模块的 gitlink 不受 `main` 影响；
合并后检查根工作区状态，再决定是否需要更新子模块引用。

## 禁忌

- 不要在根工作区 `git switch main`，也不要在 `main` 工作区切到开发分支。
- 不要为了消除 feat 与 main 之间的"删除子模块" diff 而修改 `main`；
  该 diff 的方向是 feat 新增、main 没有，无法也不应在 `main` 侧修复。
- 不要在 `main` 工作区运行会改动工作区的命令（子模块初始化、格式化、
  生成文件写入等）；它只应保持为上游的原样 checkout。
- 不要把 `feat` 合并进 `main` 来同步子模块；`main` 只跟上游走。

## 验证

```bash
git worktree list                                  # 两个工作区各占一个分支
git -C .worktrees/main status                      # 干净，无未跟踪的子模块目录
git -C .worktrees/main diff upstream/main HEAD     # 为空
git submodule status                               # 只在根工作区查看，子模块正常
```

## 故障处理

- **根工作区误切到 `main` 后留下子模块残留**：切回 `feat/compograph`，
  不在 `main` 上清理或提交残留；确需清理时先 `git submodule deinit -f --all`
  让目录清空，再切分支。长期做法是回到上面的分工，不再跨分支切换。
- **需要删除或重建 `main` 工作区**：
  `git worktree remove .worktrees/main` 后重新执行一次性设置命令；
  子模块的仓库缓存在 `.git/modules` 中共享，不随工作区删除而丢失。
- **工作区目录被移动或删除后 `git worktree list` 仍有记录**：
  执行 `git worktree prune` 清除失效记录。

附注：fork 的 `origin/HEAD` 目前指向 `feat/compograph`，在 GitHub 上发起
对比或 PR 时注意基分支方向；如不以开发分支为默认基分支，应在仓库设置中
把默认分支改回 `main`。
