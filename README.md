# WorkBuddy Cleaner

给 [WorkBuddy](https://www.workbuddy.cn) 的任务工作区做清理，**装在 AI 里当技能用，或直接当命令行工具用**。

在 WorkBuddy 里删除或归档任务，只会改变任务列表，**不会删除硬盘上的工作区文件夹**。这些文件夹留在 `~/WorkBuddy/` 下，时间一长会占掉几个 GB——其中通常有 80% 以上是 `node_modules` 这类可重建的依赖包。

这个工具把每个文件夹对应回它的任务、拆出体积构成、列出里面最大的文件，然后让你一次性清干净。**删除只进回收站，随时能还原；真正的永久删除只有一个入口，且必须显式确认。**

![主界面](docs/screenshot.png)

点「详情」可以看到文件夹里到底有哪些文件、各自多大：

![文件夹详情](docs/screenshot-detail.png)

## 两种用法

### 一、作为 AI 技能

把整个目录放进 WorkBuddy 的技能目录：

```bash
git clone https://github.com/MeiHaoWorld777/workbuddy-cleaner.git
mkdir -p ~/.workbuddy/skills
cp -r workbuddy-cleaner ~/.workbuddy/skills/
```

之后直接对 AI 说：

> 帮我看看 WorkBuddy 里还有多少没清干净的任务文件夹

AI 会读取 `SKILL.md`，自己扫描、汇报、等你确认后再动手。

### 二、作为命令行工具

```bash
cd workbuddy-cleaner

# 看看有什么
python3 scripts/wbclean.py scan

# 空间到底被什么占着：跨文件夹列出最大的单个文件（只读）
python3 scripts/wbclean.py topfiles --limit 15

# 看某个文件夹的明细
python3 scripts/wbclean.py files 2026-08-02-14-05-11

# 预览删除（不会真的删）
python3 scripts/wbclean.py delete 2026-08-02-14-05-11

# 确认后执行
python3 scripts/wbclean.py delete 2026-08-02-14-05-11 --confirm

# 只删依赖包，源码和素材全部保留
python3 scripts/wbclean.py delete 2026-08-02-14-05-11 --node-modules --confirm
```

### 三、网页界面

```bash
python3 scripts/wbclean.py serve
```

浏览器自动打开 `http://127.0.0.1:8787`。macOS 双击 `start.command`，Windows 双击 `start.bat`。

Windows 上命令里的 `python3` 换成 `python`，路径分隔符也能用反斜杠：

```bat
python scripts\wbclean.py scan
python scripts\wbclean.py delete 2026-08-02-14-05-11 --confirm
```

## 效果

扫描结果带**占比条**，谁最占地方一眼就看出来（下面用的是 `--demo` 演示数据）：

```
$ python3 scripts/wbclean.py --demo scan

文件夹                       大小  占比                   依赖包    闲置  任务
--------------------------------------------------------------------------------------------------------
2026-08-14-09-12-40      830.0 MB  ██████████ 61.0%            -    42天  示例任务：生成季度汇报…
2026-08-02-14-05-11      420.0 MB  █████      30.9%     392.9 MB    61天  示例任务：批量转换文档…  [已删]
2026-07-21-20-33-08       95.0 MB  █           7.0%            -    73天  示例任务：搭建产品落地页  [已归档]
2026-07-09-11-48-02       12.0 MB  █           0.9%            -    85天  示例任务：整理访谈录音  [已删]
2026-06-28-19-02-55        3.2 MB  █           0.2%            -    96天  示例任务：标注图片数据集
2026-06-15-08-30-19      412.0 KB  █           0.0%            -   109天  示例任务：撰写周报草稿
--------------------------------------------------------------------------------------------------------
共 6 个文件夹，合计 1.3 GB，其中依赖包 392.9 MB
依赖包占总体积 29%　███████
位置：/Users/demo/WorkBuddy
```

看单个文件夹里到底装了什么：

```
$ python3 scripts/wbclean.py files 2026-08-02-14-05-11

文件夹：/Users/demo/WorkBuddy/2026-08-02-14-05-11
合计：420.0 MB，366 个文件
--------------------------------------------------------------------------------
依赖包：
   392.9 MB  app/node_modules
--------------------------------------------------------------------------------
最大的文件：
   256.0 MB  assets/hero-video.mp4
   116.0 MB  assets/backing-track.wav
    37.0 MB  out/final-4k.png
```

网页界面顶部还有一张环形图，直观展示各部分占比。

## 核心设计：删除不是销毁

```
删除  →  ~/.workbuddy-cleaner/trash/<id>/   ← 可还原
              ↓ 只有这一步会真正释放空间
清空  →  永久删除（需 --confirm）
```

| 命令 | 作用 | 空间释放 |
| --- | --- | --- |
| `delete` | 移入回收站 | 否 |
| `history` | 查看记录，拿到 id | — |
| `restore <id>` | 原样放回原位置 | — |
| `purge --confirm` | 永久清空回收站 | **是** |

原位置已有同名文件夹时，`restore` 会拒绝执行，**绝不覆盖**。

## 安全设计

删东西的工具，安全必须是第一位的。一共七层限制：

| 防护 | 做法 | 实测 |
| --- | --- | --- |
| 根目录白名单 | `/`、`~`、`/Users`、`/System`、`/Library` 等直接拒绝 | 通过 |
| 非默认根目录 | 用 `--root` 指别处时必须加 `--allow-custom-root` | 通过 |
| 路径穿越 | 名称含 `/`、`\`、`..`、`\0` 一律拒绝 | 通过 |
| 符号链接 | 目标或回收站里的符号链接不处理 | 通过 |
| 越界校验 | `realpath` 校验父目录必须等于工作区根目录 | 通过 |
| 自身保护 | 工具所在目录标记为受保护，不可删 | 通过 |
| 批量上限 | 一次超过 20 个需额外 `--allow-many` | 通过 |

另外：

- **删除前必须 `--confirm`**，否则只打印预览
- **绝不使用 `rm`**，全流程只有 `os.rename` / `shutil.move` / `shutil.rmtree`（且仅作用于自己的回收站）
- **TOCTOU 防护**：校验路径后、真正移动前，再校验一次
- **任务库只读**：以 `?mode=ro` 打开 `workbuddy.db`，只读标题与状态，不碰对话内容

## 命令一览

| 命令 | 说明 |
| --- | --- |
| `scan [--json] [--older N] [--files N]` | 扫描，可选只看闲置 N 天的、附带最大文件 |
| `files <名> [--limit N]` | 单文件夹明细 |
| `delete <名...> [--confirm] [--dry-run] [--node-modules]` | 移入回收站，或只删依赖包 |
| `history` | 删除记录 |
| `restore <id>` | 还原 |
| `purge [--older N] --confirm` | 永久清空 |
| `serve [--port N]` | 网页界面 |

## 数据位置

| 项目 | 路径 |
| --- | --- |
| 工作区 | `~/WorkBuddy/` |
| 回收站 | `~/.workbuddy-cleaner/trash/` |
| 删除记录 | `~/.workbuddy-cleaner/history.jsonl` |
| 任务库（只读） | `~/.workbuddy/workbuddy.db` |

## 环境要求

- **macOS / Windows / Linux** 均可
- Python 3.9+，无第三方依赖

| 平台 | 启动界面 | 说明 |
| --- | --- | --- |
| macOS | 双击 `start.command` | 首次提示"无法验证开发者"时右键选「打开」 |
| Windows | 双击 `start.bat` | 需要已安装 Python 并加入 PATH |
| Linux | `python3 scripts/wbclean.py serve` | 无桌面时用命令行模式 |

回收站由工具自己管理（`~/.workbuddy-cleaner/trash/`），不依赖系统废纸篓，所以三个平台行为一致、都能还原。

## 常见问题

**Q：为什么删了任务还占空间？**
删除和归档只作用于任务列表。要收回空间，必须单独清文件夹。

**Q：删掉 `node_modules` 会影响项目吗？**
不会。它是 `npm install` 下载的第三方依赖，源码在就能重建，通常占项目 80%~90%。

**Q：会不会读到我的对话？**
不会。只读 `sessions` 表里的任务标题、状态和时间。

**Q：支持 Windows 吗？**
暂不支持。

## 开发与扩展

想加清理目标、改输出样式，或者移植到别的系统，看 [docs/DEVELOPING.md](docs/DEVELOPING.md)——里面有数据流、代码分区表、七条安全红线，以及换系统要改的位置清单。

改完跑一遍自检（17 个用例，纯标准库，不需要装东西）：

```bash
python3 tests/test_wbclean.py
```

## License

[MIT](LICENSE)
