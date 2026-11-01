# 开发与适配指南

写给想改这个工具的人——**也包括想改它的 AI**。

如果你是被用户要求"改造这个清理工具"的 AI，请先读完第 3 节的红线，再动手。改完必须跑一遍第 6 节的测试。

---

## 1. 先理解数据流

```
scan() ──► items[] ──► 命令行表格 / 网页图表
                          │
                          ▼
                 用户勾选要删的项目
                          │
                          ▼
        perform(action, names) ──► move_to_trash()
                          │              │
                          │              ├─► ~/.workbuddy-cleaner/trash/<id>/
                          │              └─► ~/.workbuddy-cleaner/history.jsonl
                          ▼
                 restore(id)  或  purge(confirm)
                   （可还原）        （真正释放空间）
```

一句话概括设计哲学：**删除不是销毁，而是转移到自己的回收站；销毁是单独的、需要显式确认的动作。**

## 2. 文件结构

| 文件 | 作用 | 改它会影响 |
| --- | --- | --- |
| `scripts/wbclean.py` | 全部核心逻辑：扫描、校验、删除、还原、HTTP 服务、CLI | 一切 |
| `static/index.html` | 网页界面，纯原生 JS，无构建步骤 | 只影响界面 |
| `SKILL.md` | 技能说明，AI 读它决定怎么操作 | AI 的行为 |
| `README.md` | 给人看的文档 | 不影响运行 |
| `tests/test_wbclean.py` | 自检脚本 | 不影响运行 |
| `start.command` / `start.bat` | 双击启动 | 只影响启动方式 |

`wbclean.py` 内部按顺序分成几块，改代码时按块定位：

| 区块 | 主要函数 |
| --- | --- |
| 显示工具 | `human` `_width` `_pad` `_clip` `_bar` `setup_console` |
| 目录度量 | `dir_size` `top_files` `find_node_modules` |
| 任务信息 | `load_tasks` `find_task_db` |
| 路径安全 | `forbidden_roots` `check_root` `protected_names` `resolve_target` |
| 扫描 | `scan` `workspace_top_files` |
| 回收站 | `move_to_trash` `restore` `purge` `load_history` `append_history` |
| 批量执行 | `perform` |
| 网页服务 | `Handler` `cmd_serve` |
| 命令行 | `cmd_scan` `cmd_topfiles` `cmd_files` `cmd_delete` `cmd_history` `main` |

## 3. 红线：这七条不能破

改动时如果和下面任何一条冲突，停下来，换个方案。

1. **绝不引入 `rm` / `del` / `shutil.rmtree` 去删用户文件。**
   `shutil.rmtree` 在整个项目里只允许出现在 `purge()` 里，且只能作用于 `TRASH_DIR` 的子目录。
2. **销毁只有一个入口。** 任何新增的删除能力，都必须是"移入回收站"，不能新增直接销毁的路径。
3. **所有用户传入的名字都要过 `resolve_target()`。** 它负责拒绝路径穿越、绝对路径、符号链接、越界和受保护目录。
4. **受保护目录不能被删。** 包括工具自身所在的目录链（`protected_names()`）。
5. **批量要有上限。** 超过 `MAX_BATCH` 必须要求额外确认。
6. **写操作要有确认。** CLI 靠 `--confirm`，网页靠二次弹窗。没有确认就只能预览。
7. **任务库只读。** 访问 `workbuddy.db` 必须带 `?mode=ro`，且只读 `sessions` 表的标题/状态/时间，不碰消息正文。

## 4. 常见改造怎么做

### 4.1 增加一种清理目标（例如只删 build/ 或 dist/）

现在只有两种 action：`trash`（整个文件夹）和 `node_modules`（只删依赖）。

以"只删 `dist/`"为例，需要动四处：

1. `find_node_modules()` 旁边照抄一个 `find_build_dirs(path)`，把匹配的目录名改成你要的集合
2. `perform()` 里加一个 `elif action == "build":` 分支，逻辑与 `node_modules` 分支一致
3. `Handler.do_POST` 里的白名单 `("trash", "node_modules")` 加上新的 action
4. `cmd_delete()` 里把 `--node-modules` 的布尔值换成 action 枚举，或者再加一个 `--build` 参数

**关键**：新的分支里，目标路径仍要校验"必须位于被处理的文件夹之内"，不要图省事跳过。

### 4.2 改输出样式

- 终端占比条：`_bar()`，宽度是调用处传的 `width`
- 表格列宽：`cmd_scan()` 里的 `cols` 列表
- 网页环形图：`static/index.html` 里的 `renderChart()`，颜色在 `PALETTE`
- 新增一种可视化：在 `render()` 里调用，数据来自 `state.items`

改配色只动 `PALETTE` 和 CSS 变量即可，不需要碰 Python。

### 4.3 加一个子命令

1. 在 `main()` 里 `sub.add_parser(...)`
2. 写 `cmd_xxx(root, ...)` 函数
3. 在 `main()` 末尾加一条 `if args.cmd == "xxx": return cmd_xxx(...)`

子命令拿到的 `root` 已经过 `check_root()` 校验，可以直接用。

### 4.4 让扫描识别更多信息

`scan()` 返回的每一项是一个 dict，加字段最省事——前端会自动忽略不认识的字段，不会崩。加完记得同步 `DEMO_ITEMS`，否则演示模式会缺字段。

## 5. 换系统要改哪里

当前版本 macOS / Windows / Linux 都能跑。如果要移植到别的环境（比如完全没有图形界面的服务器），改这几处：

| 位置 | 现在的实现 | 换环境要改什么 |
| --- | --- | --- |
| `forbidden_roots()` | 按平台生成禁用目录（macOS 的系统目录 / Windows 的各盘符与系统目录 / Linux 的 `/usr` 等） | 换了系统就补上该系统的敏感目录 |
| `find_task_db()` | 依次尝试 `~/.workbuddy/workbuddy.db`、Windows 的 `%APPDATA%\WorkBuddy\...` | WorkBuddy 换了数据目录，就在这里加候选路径；找不到会自动退化为"不显示任务标题" |
| `open_in_file_manager()` | macOS 用 `open`，Windows 用 `os.startfile`，Linux 用 `xdg-open` | 无桌面环境时改成打印路径 |
| `setup_console()` | 尝试把输出切成 UTF-8 | 老终端不支持时靠 `_bar_char()` 自动退回 ASCII 方块 |
| `_bar_char()` | 测当前编码能否输出 `█`，不能就换 `#` | 一般不用改 |
| `start.command` / `start.bat` | 双击启动脚本 | 新平台写一个对应的启动脚本 |
| `_move()` | 同盘用 `os.rename`，失败退回 `shutil.move` | 跨卷/跨盘场景已覆盖，一般不用改 |
| 路径分隔符 | 同时拒绝 `/` 和 `\` | 一般不用改 |

**已知限制**：Windows 上超过 260 字符的长路径可能失败（系统限制），目前没有做 `\\?\` 前缀处理。

## 6. 改完怎么验证

```bash
python3 tests/test_wbclean.py
```

20 个用例，覆盖：尺寸计算、占比条、中英混排宽度、扫描排序、依赖目录识别、全局大文件榜（排序／门槛／只读／跳过依赖与隐藏目录／演示隔离）、六类路径攻击拦截、禁用根目录、删除→还原闭环、重复还原、还原不覆盖、只删依赖、批量上限、清空需确认、演示模式。

**任何改动后测试必须全绿。** 如果新增了能力，请同时补一个用例。

想手动看一眼效果：

```bash
python3 scripts/wbclean.py --demo scan     # 不碰真实文件
python3 scripts/wbclean.py --demo serve    # 演示模式界面，删除接口被锁死
```

## 7. 发版流程

1. 改 `scripts/wbclean.py` 顶部的 `VERSION`
2. 改 `SKILL.md` frontmatter 里的 `version`
3. 跑测试
4. 如需更新截图：`python3 scripts/wbclean.py --demo serve`，再用无头浏览器截图（注意 `--demo` 才会输出脱敏的演示数据）
5. 提交

**截图和文档示例必须用 `--demo` 生成**，不要用真实数据——里面会有使用者本人的目录路径和任务名。

## 8. 给 AI 的额外提醒

- 改代码前先跑一遍测试，确认基线是绿的
- 不要为了"方便"绕过 `resolve_target()`，也不要给 `purge` 加"跳过确认"的开关
- 如果用户要求"直接删掉别问"，先说明这个工具的删除是可还原的移入回收站，真正销毁需要显式 `purge --confirm`
- 修改 `SKILL.md` 里的铁律章节要格外谨慎，那是约束你自己行为的部分
