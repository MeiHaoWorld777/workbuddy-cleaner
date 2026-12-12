#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wbclean — WorkBuddy 工作区清理工具（核心脚本）

背景：在 WorkBuddy 里删除或归档任务，只会改变任务列表，不会删除硬盘上的
工作区文件夹。日积月累，这些文件夹会占掉大量空间，其中多数是可重建的
node_modules。

本脚本提供：扫描、文件明细、全局大文件榜、删除、删除记录、还原、彻底清空、网页界面。

安全原则：
  1. 只操作工作区根目录下的直接子目录
  2. 删除不销毁，只是移动到本工具管理的回收站，可精确还原
  3. 真正的永久删除只有一个入口 purge，且必须显式确认
  4. 任何情况下都不使用 rm
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import time
import unicodedata
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

VERSION = "2.2.1"

HOME = Path.home()
DEFAULT_ROOT = HOME / "WorkBuddy"
DB_PATH = HOME / ".workbuddy" / "workbuddy.db"
STATE_DIR = HOME / ".workbuddy-cleaner"
TRASH_DIR = STATE_DIR / "trash"
HISTORY_FILE = STATE_DIR / "history.jsonl"
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def find_task_db() -> Path:
    """定位 WorkBuddy 的任务数据库；找不到时返回首选候选路径。

    各平台的工作目录不同，这里逐个尝试，读不到就退化为不显示任务标题。
    """
    candidates = [HOME / ".workbuddy" / "workbuddy.db"]
    if os.name == "nt":
        for env in ("APPDATA", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                candidates.append(Path(base) / "WorkBuddy" / "workbuddy.db")
                candidates.append(Path(base) / "workbuddy" / "workbuddy.db")
    for path in candidates:
        try:
            if path.exists():
                return path
        except OSError:
            continue
    return candidates[0]


def open_in_file_manager(path: Path):
    """在系统文件管理器里打开目录，跨平台。"""
    target = str(path)
    if platform.system() == "Darwin":
        subprocess.Popen(["open", target])
    elif os.name == "nt":
        os.startfile(target)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", target])

# 绝不允许作为工作区根目录的位置（按平台生成）
def forbidden_roots() -> set:
    roots = {
        Path("/"), Path("/Users"), Path("/System"), Path("/Library"),
        Path("/Applications"), Path("/private"), Path("/Volumes"), HOME,
    }
    if os.name == "nt":
        import string
        for letter in string.ascii_uppercase:
            drive = Path(letter + ":\\")
            try:
                if drive.exists():
                    roots.add(drive)
            except OSError:
                pass
        for env in ("SystemRoot", "windir", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
            value = os.environ.get(env)
            if value:
                roots.add(Path(value))
    elif sys.platform.startswith("linux"):
        roots.update({Path("/usr"), Path("/etc"), Path("/var"), Path("/boot"), Path("/home")})
    return roots

MAX_BATCH = 20           # 单次最多处理的文件夹数
DEFAULT_TOP_FILES = 8    # 文件明细默认条数
DEFAULT_GLOBAL_TOP = 15  # 全局大文件榜默认条数
DEFAULT_MIN_SIZE_MB = 1  # 大文件榜默认只看 1 MB 以上的单个文件

# 只有这些目录名才当作「可再生缓存」单独统计。
# 其它隐藏目录（.workbuddy 的任务记忆、.git 的历史等）必须算作正常内容，
# 否则会给出"这些可以直接删"的危险暗示。
CACHE_DIR_NAMES = {
    ".cache", ".tmp", ".temp", ".npm", ".pnpm-store", ".yarn",
    ".gradle", ".next", ".nuxt", ".parcel-cache", ".turbo",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "__pycache__",
}

# 演示数据：仅在 --demo 下使用，不读取、不修改任何真实文件。
# 用途是让人在不冒风险的情况下预览界面，也方便截取文档配图。
_DEMO_RAW = [
    ("2026-08-14-09-12-40", "示例任务：生成季度汇报演示稿", 870_318_080, 1284, 42, 0, "completed", False),
    ("2026-08-02-14-05-11", "示例任务：批量转换文档为 PDF", 440_401_920, 366, 61, 412_000_000, "completed", True),
    ("2026-07-21-20-33-08", "示例任务：搭建产品落地页", 99_614_720, 918, 73, 0, "archived", False),
    ("2026-07-09-11-48-02", "示例任务：整理访谈录音", 12_582_912, 47, 85, 0, "completed", True),
    ("2026-06-28-19-02-55", "示例任务：标注图片数据集", 3_355_443, 210, 96, 0, "completed", False),
    ("2026-06-15-08-30-19", "示例任务：撰写周报草稿", 421_888, 12, 109, 0, "completed", False),
]

DEMO_ITEMS = [
    {
        "name": name,
        "path": "/Users/demo/WorkBuddy/" + name,
        "size": size,
        "files": files,
        "mtime": int(time.time()) - age * 86400,
        "ageDays": age,
        "nmSize": nm,
        "nmCount": 1 if nm else 0,
        "task": task,
        "status": status,
        "deleted": deleted,
        "protected": False,
    }
    for name, task, size, files, age, nm, status, deleted in _DEMO_RAW
]

DEMO_FILES = [
    {"size": 268_435_456, "rel": "assets/hero-video.mp4", "abs": "assets/hero-video.mp4"},
    {"size": 121_634_816, "rel": "assets/backing-track.wav", "abs": "assets/backing-track.wav"},
    {"size": 38_797_312, "rel": "out/final-4k.png", "abs": "out/final-4k.png"},
    {"size": 12_582_912, "rel": "src/fonts/SourceHanSans.otf", "abs": "src/fonts/SourceHanSans.otf"},
    {"size": 5_242_880, "rel": "docs/方案说明.pdf", "abs": "docs/方案说明.pdf"},
    {"size": 1_048_576, "rel": "src/index.ts", "abs": "src/index.ts"},
]

DEMO_NODE_MODULES = [
    {"rel": "app/node_modules", "size": 412_000_000, "abs": "app/node_modules"},
]

# 全局大文件榜的演示数据：与上面的示例文件夹配对，同样不碰真实文件
DEMO_TOP = [
    {
        "size": f["size"],
        "folder": item["name"],
        "rel": f["rel"],
        "abs": "/Users/demo/WorkBuddy/%s/%s" % (item["name"], f["rel"]),
        "task": item["task"],
        "status": item["status"],
        "deleted": item["deleted"],
        "ageDays": item["ageDays"],
    }
    for item, f in zip(DEMO_ITEMS, DEMO_FILES)
]
DEMO_TOTAL = sum(item["size"] for item in DEMO_ITEMS)


# ---------------------------------------------------------------------------
# 显示工具
# ---------------------------------------------------------------------------

def human(n: float) -> str:
    if n < 1024:
        return "%d B" % n
    n = float(n)
    for unit in ("KB", "MB", "GB"):
        n /= 1024.0
        if n < 1024:
            return "%.1f %s" % (n, unit)
    return "%.1f TB" % (n / 1024.0)


def _width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _pad(text: str, width: int, right: bool = False) -> str:
    gap = " " * max(0, width - _width(text))
    return gap + text if right else text + gap


def _clip(text: str, width: int) -> str:
    if _width(text) <= width:
        return text
    out = ""
    for ch in text:
        if _width(out + ch) > width - 1:
            return out + "…"
        out += ch
    return out


_BAR_CACHE = {}


def _bar_char() -> str:
    """终端能显示方块字符就用方块，否则退回 ASCII，避免 Windows 控制台乱码。"""
    if "c" in _BAR_CACHE:
        return _BAR_CACHE["c"]
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    try:
        "█".encode(encoding)
        char = "█"
    except (UnicodeEncodeError, LookupError):
        char = "#"
    _BAR_CACHE["c"] = char
    return char


def _bar(value: float, maximum: float, width: int = 10) -> str:
    """用方块字符画一条占比条，让体积差别一眼可见。"""
    if maximum <= 0 or value <= 0:
        return " " * width
    filled = int(round(value / maximum * width))
    filled = max(1, min(width, filled))
    return _bar_char() * filled + " " * (width - filled)


def setup_console():
    """尽量把输出切成 UTF-8，Windows 控制台尤其需要。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 目录度量
# ---------------------------------------------------------------------------

def dir_size(path: Path):
    """返回 (字节数, 文件数)，不跟随符号链接。"""
    total = 0
    count = 0
    for dirpath, _dirnames, filenames in os.walk(path):
        for name in filenames:
            fp = os.path.join(dirpath, name)
            try:
                st = os.lstat(fp)
                if os.path.islink(fp):
                    continue
                total += st.st_size
                count += 1
            except OSError:
                pass
    return total, count


def top_files(path: Path, limit: int = DEFAULT_TOP_FILES, skip_node_modules: bool = True):
    """列出目录里最大的若干文件，带相对路径，供用户判断值不值得留。

    默认跳过 node_modules：里面的体积由「只删依赖包」单独处理，
    混进榜单只会把真正的成果文件挤掉。
    """
    files = []
    for dirpath, dirnames, filenames in os.walk(path):
        if skip_node_modules and "node_modules" in dirnames:
            dirnames.remove("node_modules")
        for name in filenames:
            fp = os.path.join(dirpath, name)
            if os.path.islink(fp):
                continue
            try:
                size = os.lstat(fp).st_size
            except OSError:
                continue
            files.append({
                "size": size,
                "rel": os.path.relpath(fp, path),
                "abs": fp,
            })
    files.sort(key=lambda x: -x["size"])
    return files[:limit]


def find_node_modules(path: Path):
    found = []
    for dirpath, dirnames, _filenames in os.walk(path):
        if "node_modules" in dirnames:
            nm = Path(dirpath) / "node_modules"
            if not nm.is_symlink():
                size, _ = dir_size(nm)
                found.append({"abs": str(nm), "rel": str(nm.relative_to(path)), "size": size})
            dirnames.remove("node_modules")
    return found


# ---------------------------------------------------------------------------
# 任务信息（只读）
# ---------------------------------------------------------------------------

def load_tasks(root: Path) -> dict:
    """从 WorkBuddy 数据库读取任务标题与状态。只读，不写。"""
    tasks = {}
    db = find_task_db()
    if not db.exists():
        return tasks
    try:
        con = sqlite3.connect("file:%s?mode=ro" % db.as_posix(), uri=True, timeout=2)
        rows = con.execute(
            "SELECT cwd, COALESCE(NULLIF(custom_title,''), NULLIF(title,''), ''), "
            "status, deleted_at FROM sessions"
        ).fetchall()
        con.close()
    except Exception:
        return tasks

    prefix = str(root)
    for cwd, title, status, deleted_at in rows:
        if not cwd or not cwd.startswith(prefix):
            continue
        name = os.path.basename(cwd.rstrip("/"))
        tasks[name] = {
            "title": title,
            "status": status or "",
            "deleted": deleted_at is not None and deleted_at != -1,
        }
    return tasks


# ---------------------------------------------------------------------------
# 路径安全
# ---------------------------------------------------------------------------

def check_root(root: Path, allow_custom: bool) -> Path:
    """校验工作区根目录。防止把家目录、根目录当成工作区。"""
    resolved = root.expanduser().resolve()

    blocked = forbidden_roots()
    if resolved in blocked or str(resolved) in {str(p) for p in blocked}:
        raise SystemExit("拒绝：%s 不允许作为工作区根目录" % resolved)
    if not resolved.is_dir():
        raise SystemExit("找不到目录：%s" % resolved)
    if len(resolved.parts) <= 2:
        raise SystemExit("拒绝：%s 层级过浅，可能是系统目录" % resolved)

    if resolved != DEFAULT_ROOT.resolve() and not allow_custom:
        raise SystemExit(
            "注意：你指定的是非默认工作区 %s\n"
            "如果确认无误，加上 --allow-custom-root 再运行。" % resolved
        )
    return resolved


def protected_names(root: Path) -> set:
    """保护本工具自身所在的目录链。"""
    names = set()
    here = Path(__file__).resolve().parent
    try:
        rel = here.relative_to(root)
        if rel.parts:
            names.add(rel.parts[0])
    except ValueError:
        pass
    return names


def resolve_target(root: Path, name: str) -> Path:
    """把用户给的名字解析成可安全操作的目标路径。

    拒绝：空名、路径分隔符、符号链接、越界、受保护目录。
    """
    if not isinstance(name, str) or not name or name in (".", ".."):
        raise ValueError("非法名称")
    if "/" in name or "\\" in name or "\x00" in name:
        raise ValueError("名称含路径分隔符")

    target = root / name
    if target.is_symlink():
        raise ValueError("拒绝处理符号链接")
    if not target.exists():
        raise ValueError("目标不存在")
    if not target.is_dir():
        raise ValueError("不是文件夹")

    real_parent = Path(os.path.realpath(target)).parent
    if real_parent != Path(os.path.realpath(root)):
        raise ValueError("目标越出工作区范围")
    if name in protected_names(root):
        raise ValueError("受保护目录（本工具所在位置）")
    return target


# ---------------------------------------------------------------------------
# 扫描
# ---------------------------------------------------------------------------

def scan(root: Path, older_days: int = 0, demo: bool = False) -> list:
    if demo:
        return [dict(item) for item in DEMO_ITEMS]

    tasks = load_tasks(root)
    guards = protected_names(root)
    items = []

    for entry in sorted(root.iterdir()):
        name = entry.name
        if name.startswith(".") or entry.is_symlink() or not entry.is_dir():
            continue
        size, count = dir_size(entry)
        nms = find_node_modules(entry)
        info = tasks.get(name, {})
        mtime = entry.stat().st_mtime

        if older_days and (time.time() - mtime) < older_days * 86400:
            continue

        items.append({
            "name": name,
            "path": str(entry),
            "size": size,
            "files": count,
            "mtime": int(mtime),
            "ageDays": int((time.time() - mtime) / 86400),
            "nmSize": sum(x["size"] for x in nms),
            "nmCount": len(nms),
            "task": info.get("title", ""),
            "status": info.get("status", ""),
            "deleted": bool(info.get("deleted", False)),
            "protected": name in guards,
        })

    items.sort(key=lambda x: -x["size"])
    return items


def workspace_top_files(root: Path, limit: int = DEFAULT_GLOBAL_TOP,
                        min_size: int = 0, older_days: int = 0,
                        demo: bool = False) -> dict:
    """跨所有任务文件夹汇总最大的文件，回答"空间到底被什么占着"。

    这是纯读取操作：不移动、不删除任何文件，也不进入 node_modules 与隐藏目录。
    返回 {"items": [...], "total": 可见文件总量, "skippedNm": 跳过的依赖包体积,
          "hidden": 跳过的隐藏目录体积, "folders": 参与统计的文件夹数}
    """
    if demo:
        return {
            "items": [dict(f) for f in DEMO_TOP][:limit],
            "total": DEMO_TOTAL,
            "skippedNm": sum(x["nmSize"] for x in DEMO_ITEMS),
            "hidden": 41_943_040,
            "folders": len(DEMO_ITEMS),
        }

    tasks = load_tasks(root)
    items = []
    total = 0
    skipped_nm = 0
    hidden = 0
    folders = 0
    now = time.time()

    for entry in sorted(root.iterdir()):
        if entry.name.startswith(".") or entry.is_symlink() or not entry.is_dir():
            continue
        age_days = int((now - entry.stat().st_mtime) / 86400)
        if older_days and age_days < older_days:
            continue
        folders += 1
        info = tasks.get(entry.name, {})

        for dirpath, dirnames, filenames in os.walk(entry):
            # 依赖包和隐藏目录都不作为候选文件，但体积必须计入总量，否则占比虚高。
            # 依赖包走「只删 node_modules」，隐藏目录多是 .cache/.tmp 这类可再生缓存。
            keep = []
            for d in dirnames:
                sub = Path(dirpath) / d
                if d == "node_modules":
                    if not sub.is_symlink():
                        skipped_nm += dir_size(sub)[0]
                elif d in CACHE_DIR_NAMES:
                    hidden += dir_size(sub)[0]
                else:
                    # 其它隐藏目录（.workbuddy、.git 等）照常计入内容，
                    # 不能一概当成可删缓存——.workbuddy 里存的是任务记忆。
                    keep.append(d)
            dirnames[:] = keep

            for name in filenames:
                fp = os.path.join(dirpath, name)
                if os.path.islink(fp):
                    continue
                try:
                    size = os.lstat(fp).st_size
                except OSError:
                    continue
                total += size
                if size < min_size:
                    continue
                items.append({
                    "size": size,
                    "folder": entry.name,
                    "rel": os.path.relpath(fp, entry),
                    "abs": fp,
                    "task": info.get("title", ""),
                    "status": info.get("status", ""),
                    "deleted": bool(info.get("deleted", False)),
                    "ageDays": age_days,
                })

    items.sort(key=lambda x: -x["size"])
    return {
        "items": items[:limit],
        "total": total + skipped_nm + hidden,
        "skippedNm": skipped_nm,
        "hidden": hidden,
        "folders": folders,
    }


# ---------------------------------------------------------------------------
# 回收站与历史
# ---------------------------------------------------------------------------

def ensure_state():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    TRASH_DIR.mkdir(parents=True, exist_ok=True)


def _next_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + str(int(time.time() * 1000) % 1000)


def load_history() -> list:
    if not HISTORY_FILE.exists():
        return []
    records = []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        pass
    return records


def append_history(record: dict):
    ensure_state()
    with open(HISTORY_FILE, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _move(src: Path, dest: Path):
    """同盘直接重命名，跨盘退回复制。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(str(src), str(dest))
    except OSError:
        shutil.move(str(src), str(dest))


def move_to_trash(root: Path, target: Path, kind: str = "folder") -> dict:
    """把目标移入本工具回收站，并写入历史。返回操作记录。"""
    ensure_state()

    size, count = dir_size(target)
    entry_id = _next_id()
    dest = TRASH_DIR / entry_id

    # 移动前重新校验一次，避免校验与执行之间路径被替换（TOCTOU）
    real = Path(os.path.realpath(target))
    root_real = Path(os.path.realpath(root))
    inside = real != root_real and (root_real in real.parents)
    if not inside:
        raise ValueError("目标越出工作区范围")
    if target.is_symlink():
        raise ValueError("拒绝处理符号链接")

    _move(target, dest)

    tasks = load_tasks(root)
    info = tasks.get(target.name, {})
    record = {
        "id": entry_id,
        "name": target.name,
        "path": str(target),
        "root": str(root),
        "trash": str(dest),
        "size": size,
        "files": count,
        "kind": kind,
        "task": info.get("title", ""),
        "deleted_task": bool(info.get("deleted", False)),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "ts": int(time.time()),
        "restored": False,
    }
    append_history(record)
    return record


def purge(older_days: int = 0, confirm: bool = False) -> dict:
    """永久删除回收站内容，真正释放空间。这是唯一的销毁入口。"""
    if not TRASH_DIR.exists():
        return {"ok": True, "freed": 0, "removed": []}
    if not confirm:
        raise SystemExit("永久删除不可恢复。确认请加 --confirm")

    removed = []
    freed = 0
    now = time.time()
    trash_real = Path(os.path.realpath(TRASH_DIR))

    # 用「删除时间」判断新旧，而不是文件自身的 mtime。
    # 否则 purge --older 7 会把「内容很旧、但昨天刚删」的项目误清掉。
    deleted_at = {}
    for rec in load_history():
        trash_path = rec.get("trash")
        ts = rec.get("ts")
        if trash_path and isinstance(ts, (int, float)):
            deleted_at[Path(trash_path).name] = float(ts)

    cutoff = now - older_days * 86400 if older_days else None

    for child in TRASH_DIR.iterdir():
        if child.is_symlink():
            continue
        if Path(os.path.realpath(child)).parent != trash_real:
            continue
        if cutoff is not None:
            when = deleted_at.get(child.name)
            if when is None:
                when = child.stat().st_mtime
            if when > cutoff:
                continue
        size, _ = dir_size(child)
        shutil.rmtree(child)          # 只作用于本工具自己的回收站
        freed += size
        removed.append(child.name)

    return {"ok": True, "freed": freed, "removed": removed}


def restore(entry_id: str) -> dict:
    """把回收站里的项目放回原位置。原位置已存在则不覆盖。"""
    records = load_history()
    record = None
    for r in records:
        if r.get("id") == entry_id:
            record = r
            break
    if not record:
        return {"ok": False, "error": "找不到记录：%s" % entry_id}
    if record.get("restored"):
        return {"ok": False, "error": "该项目已经还原过了"}

    src = Path(record["trash"])
    dest = Path(record["path"])

    # 还原也要过一遍校验：记录被改过时，不能把回收站以外的东西搬出去。
    trash_real = Path(os.path.realpath(TRASH_DIR))
    if Path(os.path.realpath(src)).parent != trash_real:
        return {"ok": False, "error": "记录指向的位置不在回收站内，已拒绝"}

    # 放回的位置必须落在当初的工作区里（老记录没有 root 字段时退回用户主目录）
    allowed = record.get("root")
    allowed_real = Path(os.path.realpath(allowed)) if allowed else HOME.resolve()
    dest_real = Path(os.path.realpath(dest))
    if dest_real == allowed_real or allowed_real not in dest_real.parents:
        return {"ok": False, "error": "记录的原路径不在工作区内，已拒绝：%s" % dest}

    if not src.exists():
        return {"ok": False, "error": "回收站里已经找不到该项目（可能已被清空）"}
    if dest.exists():
        return {"ok": False, "error": "原位置已存在同名文件夹，未覆盖：%s" % dest}
    if not dest.parent.is_dir():
        return {"ok": False, "error": "原目录已不存在：%s" % dest.parent}

    _move(src, dest)

    record["restored"] = True
    record["restored_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    # 先写临时文件再替换，避免中途出错把整份历史截断
    try:
        tmp = HISTORY_FILE.with_suffix(".jsonl.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            for r in records:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(str(tmp), str(HISTORY_FILE))
    except OSError:
        pass

    return {"ok": True, "name": record["name"], "path": str(dest)}


# ---------------------------------------------------------------------------
# 批量删除
# ---------------------------------------------------------------------------

def perform(root: Path, action: str, names: list, allow_many: bool = False) -> dict:
    if len(names) > MAX_BATCH and not allow_many:
        return {
            "ok": False,
            "error": "一次最多处理 %d 个文件夹，确认无误请加 --allow-many" % MAX_BATCH,
            "processed": [], "errors": [], "freed": 0,
        }

    processed, errors = [], []
    for name in names:
        try:
            target = resolve_target(root, name)
        except ValueError as exc:
            errors.append({"name": name, "error": str(exc)})
            continue

        try:
            if action == "node_modules":
                nms = find_node_modules(target)
                if not nms:
                    errors.append({"name": name, "error": "没有找到 node_modules"})
                    continue
                got = 0
                recs = []
                for nm in nms:
                    src = Path(nm["abs"])
                    if Path(os.path.realpath(src)).parent.parent != Path(os.path.realpath(target)) and \
                       not str(os.path.realpath(src)).startswith(str(os.path.realpath(target)) + os.sep):
                        continue
                    rec = move_to_trash(root, src, kind="node_modules")
                    got += rec["size"]
                    recs.append(rec["id"])
                processed.append({"name": name, "freed": got, "ids": recs})
            else:
                rec = move_to_trash(root, target, kind="folder")
                processed.append({"name": name, "freed": rec["size"], "ids": [rec["id"]]})
        except Exception as exc:  # noqa: BLE001
            errors.append({"name": name, "error": str(exc)})

    return {
        "ok": not errors,
        "freed": sum(p["freed"] for p in processed),
        "processed": processed,
        "errors": errors,
    }


# ---------------------------------------------------------------------------
# 网页界面
# ---------------------------------------------------------------------------

class Handler(SimpleHTTPRequestHandler):
    root: Path = DEFAULT_ROOT
    demo: bool = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def log_message(self, fmt, *args):
        pass

    def _json(self, payload, code=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        query = {}
        if "?" in self.path:
            for pair in self.path.split("?", 1)[1].split("&"):
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    query[unquote(k)] = unquote(v)

        if path.startswith("/api/scan"):
            self._json({
                "version": VERSION,
                "root": "/Users/demo/WorkBuddy" if self.demo else str(self.root),
                "items": scan(self.root, demo=self.demo),
                "taskDb": find_task_db().exists(),
                "maxBatch": MAX_BATCH,
                "demo": self.demo,
            })
            return

        if path.startswith("/api/files"):
            name = query.get("name", "")
            if self.demo:
                self._json({
                    "ok": True,
                    "name": name,
                    "path": "/Users/demo/WorkBuddy/" + name,
                    "nodeModules": DEMO_NODE_MODULES,
                    "files": DEMO_FILES,
                })
                return
            try:
                target = resolve_target(self.root, name)
            except ValueError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
                return
            limit = int(query.get("limit", DEFAULT_TOP_FILES))
            self._json({
                "ok": True,
                "name": name,
                "path": str(target),
                "nodeModules": find_node_modules(target),
                "files": top_files(target, limit),
            })
            return

        if path.startswith("/api/history"):
            records = load_history()
            for r in records:
                try:
                    r["exists"] = Path(r["trash"]).exists()
                except Exception:
                    r["exists"] = False
            self._json({"ok": True, "records": records[-200:], "trash": str(TRASH_DIR)})
            return

        if path in ("/", "/index.html"):
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        path = self.path.split("?")[0]
        if not path.startswith("/api/"):
            self._json({"ok": False, "error": "未知接口"}, 404)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except Exception as exc:
            self._json({"ok": False, "error": "请求格式错误: %s" % exc}, 400)
            return

        action = payload.get("action")

        # 演示模式下一切写操作都拒绝，绝不碰真实文件
        if self.demo and action != "open_trash":
            self._json({"ok": False, "error": "演示模式：不会改动任何文件"}, 400)
            return

        if path.endswith("/action"):
            if action == "open_trash":
                ensure_state()
                try:
                    open_in_file_manager(STATE_DIR)
                except Exception:
                    pass
                self._json({"ok": True})
                return
            if action not in ("trash", "node_modules"):
                self._json({"ok": False, "error": "未知操作"}, 400)
                return
            names = payload.get("names") or []
            if not isinstance(names, list) or not names:
                self._json({"ok": False, "error": "没有选中任何项目"}, 400)
                return
            self._json(perform(self.root, action, names, allow_many=True))
            return

        if path.endswith("/restore"):
            self._json(restore(payload.get("id", "")))
            return

        if path.endswith("/purge"):
            try:
                self._json(purge(confirm=bool(payload.get("confirm"))))
            except SystemExit as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
            return

        self._json({"ok": False, "error": "未知接口"}, 404)


def cmd_serve(root: Path, port: int, open_browser: bool, demo: bool = False) -> int:
    if not (STATIC_DIR / "index.html").is_file():
        print("找不到界面文件：%s" % (STATIC_DIR / "index.html"), file=sys.stderr)
        print("网页模式需要完整的项目目录；命令行子命令（scan / topfiles / delete 等）不受影响。",
              file=sys.stderr)
        return 1

    Handler.root = root
    Handler.demo = demo
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as exc:
        print("端口 %d 启动失败：%s" % (port, exc), file=sys.stderr)
        return 1
    url = "http://127.0.0.1:%d" % port
    print("wbclean %s · 工作区 %s" % (VERSION, root))
    print("打开 %s  （Ctrl+C 退出）" % url)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出")
    return 0


# ---------------------------------------------------------------------------
# 命令行
# ---------------------------------------------------------------------------

def cmd_scan(root: Path, as_json: bool, older: int, with_files: int, demo: bool = False) -> int:
    items = scan(root, older_days=older, demo=demo)

    if as_json:
        if with_files:
            for it in items:
                it["topFiles"] = top_files(Path(it["path"]), with_files)
        print(json.dumps({
            "root": str(root),
            "count": len(items),
            "totalSize": sum(i["size"] for i in items),
            "nodeModulesSize": sum(i["nmSize"] for i in items),
            "items": items,
        }, ensure_ascii=False, indent=2))
        return 0

    if not items:
        print("没有找到任何文件夹：%s" % root)
        return 0

    total_size = sum(i["size"] for i in items) or 1
    max_size = max(i["size"] for i in items) or 1
    nm_total = sum(i["nmSize"] for i in items)

    cols = [("文件夹", 22), ("大小", 9), ("占比", 18), ("依赖包", 9), ("闲置", 6)]
    print("  ".join(_pad(h, w, right=(i in (1, 3, 4))) for i, (h, w) in enumerate(cols)) + "  任务")
    print("-" * 104)
    for it in items:
        pct = it["size"] / total_size * 100
        bar = _bar(it["size"], max_size, 10) + " %4.1f%%" % pct
        flag = "  [已删]" if it["deleted"] else ("  [已归档]" if it["status"] == "archived" else "")
        print("  ".join([
            _pad(_clip(it["name"], 22), 22),
            _pad(human(it["size"]), 9, right=True),
            _pad(bar, 18),
            _pad(human(it["nmSize"]) if it["nmSize"] else "-", 9, right=True),
            _pad("%d天" % it["ageDays"], 6, right=True),
        ]) + "  " + _clip(it["task"] or "（无对应任务）", 24) + flag)

        if with_files:
            for f in top_files(Path(it["path"]), with_files):
                print("      %10s  %s" % (human(f["size"]), _clip(f["rel"], 66)))

    print("-" * 104)
    print("共 %d 个文件夹，合计 %s，其中依赖包 %s" % (len(items), human(total_size), human(nm_total)))
    if nm_total:
        share = nm_total / total_size * 100
        print("依赖包占总体积 %.0f%%　%s" % (share, _bar(nm_total, total_size, 24)))
    print("位置：%s" % ("/Users/demo/WorkBuddy" if demo else root))
    return 0


def cmd_topfiles(root: Path, limit: int, min_mb: float, as_json: bool,
                 older: int, demo: bool = False) -> int:
    """全局大文件榜：只读展示，不提供任何删除入口。"""
    min_size = int(min_mb * 1024 * 1024)
    data = workspace_top_files(root, limit, min_size, older, demo=demo)
    items = data["items"]

    if as_json:
        print(json.dumps({
            "root": "/Users/demo/WorkBuddy" if demo else str(root),
            "count": len(items),
            "total": data["total"],
            "minSize": min_size,
            "skippedNodeModules": data["skippedNm"],
            "hiddenDirs": data["hidden"],
            "folders": data["folders"],
            "items": items,
        }, ensure_ascii=False, indent=2))
        return 0

    print("工作区：%s" % ("/Users/demo/WorkBuddy" if demo else root))
    if not items:
        if older:
            print("没有闲置超过 %d 天的文件夹。" % older)
        elif min_size:
            print("没有找到 %s 以上的单个文件（可试 --min-size 0）。" % human(min_size))
        else:
            print("没有找到任何文件。")
        return 0

    biggest = items[0]["size"] or 1
    total = data["total"] or 1
    cond = "单个 ≥ %s" % human(min_size) if min_size else "不限大小"
    print("最大的 %d 个文件（%s），按体积降序" % (len(items), cond))
    print("-" * 118)
    print("  ".join([
        _pad("#", 4, right=True),
        _pad("大小", 9, right=True),
        _pad("占工作区", 20),
        _pad("闲置", 6, right=True),
        _pad("文件", 42),
    ]) + "  文件夹 · 任务")

    for idx, it in enumerate(items, 1):
        bar = _bar(it["size"], biggest, 10) + " %4.1f%%" % (it["size"] / total * 100)
        flag = "  [已删]" if it["deleted"] else ("  [已归档]" if it["status"] == "archived" else "")
        where = "%s · %s" % (it["folder"], it["task"] or "（无对应任务）")
        print("  ".join([
            _pad(str(idx), 4, right=True),
            _pad(human(it["size"]), 9, right=True),
            _pad(bar, 20),
            _pad("%d天" % it["ageDays"], 6, right=True),
            _pad(_clip(it["rel"], 42), 42),
        ]) + "  " + _clip(where, 30) + flag)

    print("-" * 118)
    shown = sum(i["size"] for i in items)
    print("前 %d 项合计 %s，占可见文件总量 %s 的 %.1f%%" % (
        len(items), human(shown), human(data["total"]), shown / total * 100))

    stale = [i for i in items if i["deleted"] or i["status"] == "archived"]
    if stale:
        print("其中 %d 项、%s 来自已删除／已归档任务 —— 任务在列表里消失了，文件还躺在硬盘上。"
              % (len(stale), human(sum(i["size"] for i in stale))))
    if data["skippedNm"]:
        print("另有依赖包 %s 未列入榜单（清理方式：delete <文件夹> --node-modules）"
              % human(data["skippedNm"]))
    if data["hidden"]:
        print("另有缓存目录 %s 未列入榜单（.cache/.tmp 这类可再生缓存，删前仍需自行确认）"
              % human(data["hidden"]))
    print("这里只做展示，不会删除任何东西。要清哪个文件夹：delete <文件夹名>")
    return 0


def cmd_files(root: Path, name: str, limit: int) -> int:
    try:
        target = resolve_target(root, name)
    except ValueError as exc:
        print("错误：%s" % exc, file=sys.stderr)
        return 1

    total, count = dir_size(target)
    print("文件夹：%s" % target)
    print("合计：%s，%d 个文件" % (human(total), count))
    print("-" * 80)

    nms = find_node_modules(target)
    if nms:
        print("依赖包：")
        for nm in nms:
            print("  %10s  %s" % (human(nm["size"]), nm["rel"]))
        print("-" * 80)

    print("最大的 %d 个文件：" % limit)
    for f in top_files(target, limit):
        print("  %10s  %s" % (human(f["size"]), f["rel"]))
    return 0


def cmd_delete(root: Path, names: list, confirm: bool, allow_many: bool,
               dry_run: bool, node_modules: bool = False) -> int:
    if not names:
        print("请指定要删除的文件夹名（可多个）", file=sys.stderr)
        return 1

    action = "node_modules" if node_modules else "trash"
    label = "依赖包" if node_modules else "文件夹"

    print("将要移入回收站的 %s（%d 个）：" % (label, len(names)))
    total = 0
    valid = []
    for name in names:
        try:
            target = resolve_target(root, name)
        except ValueError as exc:
            print("  跳过 %s：%s" % (name, exc))
            continue

        if node_modules:
            nms = find_node_modules(target)
            if not nms:
                print("  跳过 %s：没有找到 node_modules" % name)
                continue
            size = sum(x["size"] for x in nms)
            detail = "%d 个依赖目录" % len(nms)
        else:
            size, count = dir_size(target)
            detail = "%d 个文件" % count

        total += size
        valid.append(name)
        print("  %10s  %-12s %s" % (human(size), detail, target))

    if not valid:
        print("没有可处理的项目")
        return 1

    print("合计可释放：%s" % human(total))
    if dry_run:
        print("\n[dry-run] 未执行任何操作。去掉 --dry-run 才会真正删除。")
        return 0

    if not confirm:
        print("\n预览结束。确认执行请加 --confirm")
        print("删除后会进入 %s，可用 `restore` 还原。" % TRASH_DIR)
        return 0

    result = perform(root, action, valid, allow_many=allow_many)
    for p in result["processed"]:
        print("已移入回收站：%s（%s）" % (p["name"], human(p["freed"])))
    for e in result["errors"]:
        print("失败：%s — %s" % (e["name"], e["error"]), file=sys.stderr)
    print("\n本次释放转移：%s" % human(result["freed"]))
    print("要真正释放磁盘空间，执行：wbclean.py purge --confirm")
    return 0 if result["ok"] else 1


def cmd_history() -> int:
    records = load_history()
    if not records:
        print("还没有删除记录。")
        return 0

    print("%-22s %10s %-6s %s" % ("时间", "大小", "状态", "名称"))
    print("-" * 92)
    for r in reversed(records[-50:]):
        state = "已还原" if r.get("restored") else (
            "在回收站" if Path(r.get("trash", "")).exists() else "已清空")
        print("%-22s %10s %-6s %s" % (
            r.get("time", "")[:19],
            human(r.get("size", 0)),
            state,
            r.get("name", ""),
        ))
        print("    id: %s  →  %s" % (r.get("id"), r.get("path", "")))
    print("-" * 92)
    print("共 %d 条记录。还原：wbclean.py restore <id>" % len(records))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="wbclean",
        description="WorkBuddy 工作区清理工具：扫描、删除到回收站、可还原",
    )
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help="工作区根目录，默认 ~/WorkBuddy")
    parser.add_argument("--allow-custom-root", action="store_true", help="允许非默认工作区")
    parser.add_argument("--demo", action="store_true",
                        help="演示模式：展示样例数据，不读取也不修改任何真实文件")
    parser.add_argument("--version", action="version", version="wbclean %s" % VERSION)

    sub = parser.add_subparsers(dest="cmd")

    p_scan = sub.add_parser("scan", help="扫描并列出所有文件夹")
    p_scan.add_argument("--json", action="store_true", help="输出 JSON")
    p_scan.add_argument("--older", type=int, default=0, help="只看闲置超过 N 天的")
    p_scan.add_argument("--files", type=int, default=0, help="同时列出每个文件夹里最大的 N 个文件")

    p_files = sub.add_parser("files", help="查看某个文件夹的文件明细")
    p_files.add_argument("name")
    p_files.add_argument("--limit", type=int, default=15)

    p_top = sub.add_parser("topfiles", help="跨所有文件夹列出最大的文件（只读）")
    p_top.add_argument("--limit", type=int, default=DEFAULT_GLOBAL_TOP, help="显示条数")
    p_top.add_argument("--min-size", type=float, default=DEFAULT_MIN_SIZE_MB,
                       help="只显示大于 N MB 的单个文件，0 表示不限")
    p_top.add_argument("--older", type=int, default=0, help="只看闲置超过 N 天的文件夹")
    p_top.add_argument("--json", action="store_true", help="输出 JSON")

    p_del = sub.add_parser("delete", help="把文件夹移入回收站")
    p_del.add_argument("names", nargs="+")
    p_del.add_argument("--confirm", action="store_true", help="真正执行（否则只预览）")
    p_del.add_argument("--dry-run", action="store_true", help="只预览，绝不执行")
    p_del.add_argument("--allow-many", action="store_true", help="超过 %d 个时允许执行" % MAX_BATCH)
    p_del.add_argument("--node-modules", "--deps", dest="node_modules", action="store_true",
                       help="只删 node_modules，保留源码与素材")

    sub.add_parser("history", help="查看删除记录")

    p_restore = sub.add_parser("restore", help="从回收站还原")
    p_restore.add_argument("id")

    p_purge = sub.add_parser("purge", help="永久清空回收站（真正释放空间）")
    p_purge.add_argument("--confirm", action="store_true")
    p_purge.add_argument("--older", type=int, default=0, help="只清空 N 天前的")

    p_serve = sub.add_parser("serve", help="启动网页界面")
    p_serve.add_argument("--port", type=int, default=8787)
    p_serve.add_argument("--no-browser", action="store_true")

    args = parser.parse_args()
    setup_console()
    if args.demo:
        root = Path(args.root).expanduser().resolve()
    else:
        root = check_root(Path(args.root), args.allow_custom_root)

    if args.cmd == "scan":
        return cmd_scan(root, args.json, args.older, args.files, demo=args.demo)
    if args.cmd == "files":
        return cmd_files(root, args.name, args.limit)
    if args.cmd == "topfiles":
        return cmd_topfiles(root, args.limit, args.min_size, args.json, args.older,
                            demo=args.demo)
    if args.cmd == "delete":
        return cmd_delete(root, args.names, args.confirm, args.allow_many,
                          args.dry_run, args.node_modules)
    if args.cmd == "history":
        return cmd_history()
    if args.cmd == "restore":
        result = restore(args.id)
        if result["ok"]:
            print("已还原：%s" % result["path"])
            return 0
        print("失败：%s" % result["error"], file=sys.stderr)
        return 1
    if args.cmd == "purge":
        try:
            result = purge(older_days=args.older, confirm=args.confirm)
        except SystemExit as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print("已永久删除 %d 项，释放 %s" % (len(result["removed"]), human(result["freed"])))
        return 0
    if args.cmd == "serve":
        return cmd_serve(root, args.port, not args.no_browser, demo=args.demo)

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
