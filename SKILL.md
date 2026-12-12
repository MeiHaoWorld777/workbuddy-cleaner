---
name: workbuddy-cleaner
display_name: "WorkBuddy 工作区清理"
display_name_en: "WorkBuddy Workspace Cleaner"
description: >-
  Scan and clean WorkBuddy task workspaces under ~/WorkBuddy. Use when the user
  asks to free disk space, complains that deleted or archived WorkBuddy tasks
  still occupy space, wants to see what a task folder contains, or wants to
  delete a task folder with everything inside. Deletion always goes to a managed
  recycle bin and is reversible.
  扫描并清理 WorkBuddy 的任务工作区（~/WorkBuddy）。当用户想释放磁盘空间、抱怨删除或
  归档任务后文件夹仍占空间、想看某个任务文件夹里到底有什么、或者要一次性删掉整个
  文件夹时使用。
  触发词 / Trigger words：清理 WorkBuddy、工作区清理、任务文件夹、删不干净、释放空间、
  node_modules 占空间、workbuddy-cleaner、wbclean
description_zh: 扫描并清理 WorkBuddy 任务残留文件夹，支持文件明细、删除记录与一键还原。
description_en: Scans and cleans leftover WorkBuddy task folders, with file breakdown, history, and one-click restore.
category: system
version: "2.2.1"
author: "MeiHaoWorld777"
disable-model-invocation: false
---

# WorkBuddy 工作区清理

## 这个技能解决什么问题

WorkBuddy 里「删除任务」和「归档」**只改任务列表，不删硬盘上的文件夹**。任务文件夹会一直留在 `~/WorkBuddy/<时间戳>/`，其中往往有 80% 以上是可重建的 `node_modules`。

用户经常会误以为"删了任务就干净了"，直到磁盘满了才发现。这个技能负责把这件事讲清楚，并且真正把空间收回来。

## 铁律

执行前必须遵守，任何情况下不得绕过：

1. **只在 `~/WorkBuddy` 内操作。** 不扫描、不触碰桌面、下载、文稿、`~/Library` 等任何其他目录。
2. **未经用户明确同意，不执行 `delete`。** 先扫描、先汇报、先问清楚要删哪些，用户点头后才加 `--confirm`。
3. **删除只进回收站。** 绝不使用 `rm`、`rm -rf` 或任何直接销毁的命令。永久清空只走 `purge --confirm`，且必须单独向用户确认。
4. **优先建议"只删依赖包"。** 多数情况下 `node_modules` 就占了绝大部分空间，删它不影响任何成果文件。
5. **发现成果文件要提醒。** 如果文件夹里有视频、海报、PDF、文档等，先告诉用户"这里有你产出的东西"，再问是否真要删。

## 脚本位置

```
scripts/wbclean.py
```

无第三方依赖，Python 3.9+ 即可运行。三个平台的调用方式：

| 平台 | 命令 |
| --- | --- |
| macOS / Linux | `python3 scripts/wbclean.py <子命令>` |
| Windows | `python scripts\wbclean.py <子命令>` |

界面启动：macOS 双击 `start.command`，Windows 双击 `start.bat`。

工作区默认是 `~/WorkBuddy`（Windows 下即 `C:\Users\<用户名>\WorkBuddy`）。若用户装了非默认位置，用 `--root` 指定，并加 `--allow-custom-root`。

## 标准流程

### 第 1 步：扫描

```bash
python3 scripts/wbclean.py scan
```

输出表格包含：文件夹名、大小、文件数、依赖包占用、闲置天数、对应任务名与状态（`[已删]` / `[已归档]`）。

需要结构化数据时用 `--json`：

```bash
python3 scripts/wbclean.py scan --json
```

只想看长期没人动的：

```bash
python3 scripts/wbclean.py scan --older 30
```

### 第 2 步：汇报

用中文向用户复述关键信息，不要直接贴原始表格。至少说明：

- 一共多少个文件夹、占多少空间
- 其中依赖包占多少（这部分删了最安全）
- 哪些文件夹对应**已删除**或**已归档**的任务（这些通常是清理重点）
- 体积最大的前三项分别是什么

### 第 3 步：看明细（用户拿不准时）

```bash
python3 scripts/wbclean.py files <文件夹名> --limit 15
```

列出该文件夹的完整路径、总大小、依赖包位置，以及最大的 N 个文件。用来判断里面有没有值得保留的成果。

### 第 4 步：预览删除

**先不带 `--confirm`**，只预览：

```bash
python3 scripts/wbclean.py delete <文件夹名> [更多文件夹名...]
```

会列出每一项的大小、文件数和完整路径，以及合计可释放空间，但**不会真的删除**。

把这份预览转述给用户，明确问一句："确认把这些移入回收站吗？"

### 第 5 步：执行

用户明确同意后：

```bash
python3 scripts/wbclean.py delete <文件夹名> --confirm
```

一次超过 20 个文件夹会被拦下，需要额外加 `--allow-many`——遇到这种情况先反问用户是否真的要全删。

### 第 6 步：说明后续

告诉用户两件事：

1. 项目已进回收站，可用 `history` 查看、`restore` 还原
2. 要真正释放磁盘空间，需要 `purge --confirm`（永久删除，不可恢复）

## 空间被媒体文件占着怎么办

很多情况下 `node_modules` 是 0，但空间照样很大——真正占地方的是视频、音频、PPT 素材、导出的帧图片。这时候「只删依赖包」毫无意义。

先用只读的全局大文件榜看清楚：

```bash
python3 scripts/wbclean.py topfiles --limit 15
```

支持的参数：

| 参数 | 作用 |
| --- | --- |
| `--limit N` | 列出前 N 个，默认 20 |
| `--min-size MB` | 只显示大于 N MB 的 |
| `--older N` | 只看闲置 N 天以上的文件夹里的 |
| `--json` | 输出结构化结果 |

注意口径：`node_modules` 和隐藏目录（`.cache`、`.tmp`）**不进榜单**，但它们的体积**计入总量**，页脚会分开交代，避免百分比虚高。

看完成果文件后，再决定是删整个文件夹、还是只删其中某个大文件所在的子目录。`topfiles` 本身**没有任何删除入口**，纯只读。

## 只清依赖包

如果文件夹里有成果文件、只是嫌太占地方，只删 `node_modules`，其余全部保留：

```bash
python3 scripts/wbclean.py delete <文件夹名> --node-modules
```

同样先预览、再加 `--confirm`。删掉后项目源码、图片、视频都还在，需要时 `npm install` 就能重建。

网页界面里也有对应按钮（勾选后点「只删依赖包」）。

## 其他命令

| 命令 | 作用 |
| --- | --- |
| `scan` | 扫描清单 |
| `files <名>` | 单文件夹文件明细 |
| `topfiles` | 跨所有文件夹列出最大的文件（只读，不删任何东西） |
| `delete <名...> --confirm` | 移入回收站 |
| `history` | 查看删除记录 |
| `restore <id>` | 从回收站还原 |
| `purge --confirm` | 永久清空回收站 |
| `serve` | 启动网页界面 |

## 数据结构

| 项目 | 位置 |
| --- | --- |
| 工作区 | `~/WorkBuddy/` |
| 回收站 | `~/.workbuddy-cleaner/trash/` |
| 删除记录 | `~/.workbuddy-cleaner/history.jsonl` |
| 任务数据库（只读） | `~/.workbuddy/workbuddy.db` |

任务信息通过 `sessions` 表的 `cwd` 字段匹配，只读取标题、状态、时间，**不读取任何对话内容**。数据库以只读模式打开。

## 如果用户想改造这个技能

当用户说"能不能加个功能""换个系统怎么用""我想改一下样式"时，先读 `docs/DEVELOPING.md`，再动手。那份文档包含：

- 完整数据流与代码分区表（改哪一段找哪个函数）
- **七条安全红线**（改动不得违反，例如不得引入 `rm`、销毁只能有一个入口）
- 三类常见改造的具体步骤：新增清理目标、改输出样式、加子命令
- 换系统要改的位置清单（禁用目录、任务库路径、打开文件管理器、控制台编码、启动脚本）
- 自检方法：`python3 tests/test_wbclean.py`（23 个用例，改完必须全绿）

改造前先跑一遍测试确认基线正常，改造后必须再跑一次。**不要为了省事绕过 `resolve_target()`，也不要给 `purge` 加跳过确认的开关。**

## 常见追问

**"为什么删了任务还占空间？"**
因为删除和归档只作用于任务列表。要清空间必须单独清文件夹，这正是这个技能的作用。

**"删 node_modules 会不会搞坏项目？"**
不会。它是 `npm install` 下载的第三方依赖，源码在就能重建。

**"删错了怎么办？"**
`history` 找到记录，`restore <id>` 还原。原位置若已有同名文件夹则不会覆盖。
