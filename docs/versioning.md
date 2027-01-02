# ThemeBridge 版本管理

[项目看板](../AGENTS.md) 记录工作状态，[迭代归档](iterations/) 保存验收证据，[变更记录](../CHANGELOG.md) 面向升级用户。迭代号、开发快照和应用版本各有用途。

| 标识 | 何时建立 | 如何核对 |
|---|---|---|
| `baseline/iteration-03` | 首次把现有工作区纳入 Git，含未验收的导入代码 | `git show --stat baseline/iteration-03` |
| `iteration/NN` | 本轮目标验收通过、证据归档后，在对应提交加附注标签 | 查看标签说明、关联任务和未覆盖范围 |
| `vX.Y.Z` | 对应版本通过发布检查并决定发布后 | 对照版本号、变更记录和实际测试的提交 |

首次基线为 `3f7a0f2`。迭代 01、02 只有历史验收记录，迭代 03 的检查跨越多个工作区快照。没有覆盖全部验收项的对应提交时只归档证据，避免补打指向其他版本的标签。保留已有标签，发现问题用新提交修复。

## 日常协作

任务认领时才创建独立的 Git 工作树和分支，各自使用独立的暂存区和 `build/` 目录。待办和就绪阶段不预建。主工作树保留在 `main`，由主维护者统一更新看板和归档，合入已验收的改动。不要在其他人的工作树中切换分支。

在主工作树运行 `git status --short --branch` 和 `python3 tools/check_workflow.py`，核对在制数量。认领时更新看板的状态和负责人，再用 `git worktree list` 核对任务目录。已有工作树就进入对应目录，先检查未提交改动和分支。已有分支但未检出时，用 `git worktree add <路径> <分支>` 接续。若分支落后且没有独有提交，在干净的任务工作树中用 `git merge --ff-only main` 更新。

新任务默认使用同级目录 `../ThemeBridge-worktrees/TB-编号` 和分支 `tb-编号/简述`。首次创建时从主工作树执行以下命令，将示例编号和简述换成当前任务的值。

```sh
git worktree add -b tb-24/import-preview ../ThemeBridge-worktrees/TB-24 main &&
cd ../ThemeBridge-worktrees/TB-24 &&
git status --short --branch
```

1. 在对应工作树内编辑、构建和测试。不同任务涉及同一文件时，先约定各自负责的差异块和合入顺序。交接时提供任务号、工作树路径、分支和未提交范围。
2. 每次提交描述一个可复核的改动，主题使用任务号、类型和中文结果，如 `TB-24 test: 覆盖导入后取消预览`。把相应测试与生成源码一同纳入。用 `git add -- <文件>` 或 `git add -p` 精确暂存，检查 `git diff --cached` 和 `git diff --cached --check`。只提交本人负责的内容。
3. 合入 `main` 前复核差异，按[测试选择与停止条件](../AGENTS.md#测试选择与停止条件)核对同一候选的已有证据，补齐缺项，由主维护者在主工作树的任务行写下结果。可用 `git log --oneline --grep=TB-24` 追溯实现。归档时记录实测提交、环境、剩余风险和回退方式。进度只记在看板，避免在变更记录中重复维护。
4. 验收通过并合入 `main` 后，主维护者在交接前一并回收工作树和本地任务分支。用 `git worktree list` 核对任务路径与分支名，用 `git merge-base --is-ancestor <任务分支> main` 确认全部提交已合入。用 `git -C <路径> status --short --branch --untracked-files=all` 检查未提交改动，确认无人使用后，将需要保留的截图、日志和补丁转存到主工作树的 `build/` 下。
5. 确认工作树干净后，在主工作树的 `main` 分支上执行 `git worktree remove <路径> && git branch -d <任务分支>`。若工作树已回收，确认该分支已合入且未被其他工作树使用后，单独执行 `git branch -d <任务分支>`。用 `git worktree list` 和 `git branch --list` 复核结果。检查或清理失败时保留现场，在看板记录原因和跟进人，不使用 `--force` 或 `-D`。

## 准备发布

应用版本以 [`themebridge.__version__`](../themebridge/__init__.py) 为准，管理器和命令行共用。兼容修复递增修订号，新增兼容功能递增次版本号，不兼容改动递增主版本号。主题文件的格式版本独立维护。

1. 把本次交付内容从“未发布”移到变更记录最上方的数字版本标题，如 `## 0.1.0`，保留空的“未发布”区。写明升级影响、恢复方法和已知限制，连同版本号一起提交。
2. 在准备发布的同一提交完成构建、单元测试及对应的图形、引擎和部署验收。核对发行范围内的任务和阻塞项。真实登录等未覆盖场景须明确披露。
3. 在干净的 `main` 上运行 `python3 tools/check_workflow.py --release`。它检查任务表、未完成的 P0、版本标题、分支、未提交改动及本地重复标签。运行时结果和发布范围由维护者复核。检查命令只读，不创建标签或上传文件。
4. 确定发布后，给通过检查的提交打附注标签。在编辑器中填写变化摘要及验收记录位置，再核对标签。推送和对外发布单独执行。

```sh
commit=$(git rev-parse --verify HEAD) &&
python3 tools/check_workflow.py --release &&
version=$(./bin/themebridge --version) &&
test -n "$version" &&
git tag -a "v$version" "$commit" &&
git show --no-patch "v$version"
```

## 复现与回退

在临时目录检出基线，保留当前工作区和暂存区。以下命令在仓库根目录执行，临时目录用完后可删除。

```sh
mkdir -p build &&
snapshot="$(mktemp -d "$PWD/build/review-XXXXXXXX")" &&
git clone --local --no-hardlinks --quiet . "$snapshot" &&
git -C "$snapshot" switch --detach baseline/iteration-03 &&
git -C "$snapshot" status --short --branch &&
(cd "$snapshot" && python3 tools/tokens.py --check)
```

可将标签换成待核对的提交，用 `git diff <旧标签> HEAD -- <路径>` 定位差异。需要撤销已合入的改动时，在干净的修复分支复核 `git revert <提交>` 生成的反向提交，重跑验收后合入。不要通过重置共享分支、强推或清空工作区回退。已应用到桌面的设置由[管理器恢复流程](../README.md#应用和恢复)单独处理。仅本地的 Git 历史无法防止整盘丢失。
