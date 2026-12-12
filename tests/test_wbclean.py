#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wbclean 自检脚本（只用标准库）。

跑法：
    python3 tests/test_wbclean.py

你也可以用 pytest：
    pytest tests/ -q

重点覆盖两件事：
  1. 尺寸计算、占比条这类纯函数
  2. 删除 / 还原 / 清空 的完整闭环，以及各种越界与误删防护
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "wbclean.py"


def load_module():
    spec = importlib.util.spec_from_file_location("wbclean_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WbcleanTest(unittest.TestCase):
    def setUp(self):
        self.m = load_module()
        self.tmp = Path(tempfile.mkdtemp(prefix="wbclean-test-"))
        self.root = self.tmp / "WorkBuddy"
        self.root.mkdir()

        # 把回收站和历史记录都指到临时目录，避免污染真实数据
        self.m.STATE_DIR = self.tmp / "state"
        self.m.TRASH_DIR = self.m.STATE_DIR / "trash"
        self.m.HISTORY_FILE = self.m.STATE_DIR / "history.jsonl"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------- 辅助 ----------

    def make_folder(self, name, files=None):
        folder = self.root / name
        folder.mkdir()
        for rel, size in (files or {"a.txt": 100}).items():
            target = folder / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"x" * size)
        return folder

    # ---------- 纯函数 ----------

    def test_human(self):
        self.assertEqual(self.m.human(0), "0 B")
        self.assertEqual(self.m.human(1023), "1023 B")
        self.assertEqual(self.m.human(1024), "1.0 KB")
        self.assertEqual(self.m.human(1024 * 1024), "1.0 MB")

    def test_bar(self):
        self.assertEqual(self.m._bar(100, 100, 10).count(self.m._bar_char()), 10)
        self.assertEqual(self.m._bar(0, 100, 10).strip(), "")
        self.assertEqual(self.m._bar(1, 1000, 10).count(self.m._bar_char()), 1)

    def test_width_helpers(self):
        self.assertEqual(self.m._width("abc"), 3)
        self.assertEqual(self.m._width("中文"), 4)
        self.assertEqual(self.m._width(self.m._clip("中文中文", 5)), 5)

    # ---------- 扫描 ----------

    def test_scan_sorted_and_sized(self):
        self.make_folder("small", {"a.txt": 10})
        self.make_folder("big", {"a.txt": 500, "sub/b.txt": 500})
        items = self.m.scan(self.root)
        names = [i["name"] for i in items]
        self.assertEqual(names, ["big", "small"])
        self.assertEqual(items[0]["size"], 1000)
        self.assertEqual(items[0]["files"], 2)

    def test_scan_detects_node_modules(self):
        self.make_folder("proj", {"src/a.js": 10, "node_modules/pkg/i.js": 900})
        item = self.m.scan(self.root)[0]
        self.assertEqual(item["nmSize"], 900)
        self.assertEqual(item["nmCount"], 1)

    # ---------- 全局大文件榜 ----------

    def test_workspace_top_files_sorted_and_read_only(self):
        self.make_folder("a", {"big.bin": 5000, "small.txt": 10})
        self.make_folder("b", {"mid.bin": 3000})

        data = self.m.workspace_top_files(self.root, limit=2, min_size=1000)
        self.assertEqual([i["size"] for i in data["items"]], [5000, 3000])
        self.assertEqual(data["items"][0]["folder"], "a")
        self.assertEqual(data["items"][0]["rel"], "big.bin")
        # 门槛以下的文件不列入榜单，但仍要计入总量，否则占比虚高
        self.assertEqual(data["total"], 8010)

        # 只读：跑完之后文件必须一个不少
        self.assertTrue((self.root / "a" / "big.bin").exists())
        self.assertTrue((self.root / "a" / "small.txt").exists())

    def test_workspace_top_files_skips_deps_and_hidden(self):
        self.make_folder("proj", {"src/app.js": 100, "node_modules/pkg/i.js": 90000})
        self.make_folder("cachey", {".cache/x.bin": 4000, "keep.bin": 2000})

        data = self.m.workspace_top_files(self.root, min_size=0)
        rels = [i["rel"] for i in data["items"]]
        self.assertNotIn("node_modules/pkg/i.js", rels, "依赖包不进榜单")
        self.assertNotIn(".cache/x.bin", rels, "隐藏目录不进榜单")
        self.assertIn("keep.bin", rels)

        self.assertEqual(data["skippedNm"], 90000)
        self.assertEqual(data["hidden"], 4000)
        self.assertEqual(data["total"], 100 + 90000 + 4000 + 2000)

    def test_workspace_top_files_demo_ignores_real_files(self):
        self.make_folder("real-task", {"secret.mp4": 999})
        data = self.m.workspace_top_files(self.root, demo=True)
        self.assertTrue(all(i["folder"] != "real-task" for i in data["items"]))
        self.assertTrue(all(i["abs"].startswith("/Users/demo/") for i in data["items"]))

    # ---------- 路径防护 ----------

    def test_reject_traversal_and_absolute(self):
        for bad in ("../etc", "/tmp", "a/b", "..", "", "\\windows"):
            with self.assertRaises(ValueError):
                self.m.resolve_target(self.root, bad)

    def test_reject_missing_and_symlink(self):
        with self.assertRaises(ValueError):
            self.m.resolve_target(self.root, "not-exist")

        outside = self.tmp / "outside"
        outside.mkdir()
        (self.root / "link").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.m.resolve_target(self.root, "link")

    def test_reject_forbidden_root(self):
        for bad in (Path.home(), Path("/"), Path("/Users")):
            with self.assertRaises(SystemExit):
                self.m.check_root(bad, allow_custom=True)

    def test_requires_flag_for_custom_root(self):
        with self.assertRaises(SystemExit):
            self.m.check_root(self.root, allow_custom=False)
        self.assertEqual(self.m.check_root(self.root, allow_custom=True), self.root.resolve())

    # ---------- 删除闭环 ----------

    def test_delete_then_restore(self):
        folder = self.make_folder("task-a", {"note.md": 42})
        result = self.m.perform(self.root, "trash", ["task-a"], allow_many=True)

        self.assertTrue(result["ok"])
        self.assertFalse(folder.exists(), "原目录应已移走")
        self.assertEqual(result["freed"], 42)

        records = self.m.load_history()
        self.assertEqual(len(records), 1)
        self.assertTrue(Path(records[0]["trash"]).exists())

        restored = self.m.restore(records[0]["id"])
        self.assertTrue(restored["ok"])
        self.assertTrue(folder.exists(), "还原后目录应回来")
        self.assertEqual((folder / "note.md").stat().st_size, 42)

    def test_double_restore_rejected(self):
        self.make_folder("task-b")
        self.m.perform(self.root, "trash", ["task-b"], allow_many=True)
        rid = self.m.load_history()[0]["id"]
        self.assertTrue(self.m.restore(rid)["ok"])
        self.assertFalse(self.m.restore(rid)["ok"], "重复还原应被拒绝")

    def test_restore_never_overwrites(self):
        self.make_folder("task-c", {"old.txt": 5})
        self.m.perform(self.root, "trash", ["task-c"], allow_many=True)
        rid = self.m.load_history()[0]["id"]

        again = self.root / "task-c"
        again.mkdir()
        (again / "placeholder.txt").write_text("keep me")

        result = self.m.restore(rid)
        self.assertFalse(result["ok"])
        self.assertTrue((again / "placeholder.txt").exists(), "原有内容不能被覆盖")

    def test_node_modules_only(self):
        folder = self.make_folder("proj", {"src/a.js": 10, "node_modules/i.js": 900})
        result = self.m.perform(self.root, "node_modules", ["proj"], allow_many=True)

        self.assertTrue(result["ok"])
        self.assertEqual(result["freed"], 900)
        self.assertFalse((folder / "node_modules").exists())
        self.assertTrue((folder / "src" / "a.js").exists(), "源码必须保留")

    def test_batch_limit(self):
        names = []
        for i in range(self.m.MAX_BATCH + 1):
            names.append("f%d" % i)
            self.make_folder("f%d" % i)
        result = self.m.perform(self.root, "trash", names, allow_many=False)
        self.assertFalse(result["ok"])
        self.assertIn("最多", result["error"])
        self.assertTrue((self.root / "f0").exists(), "超限时不能删任何东西")

    def test_purge_requires_confirm(self):
        self.make_folder("task-d")
        self.m.perform(self.root, "trash", ["task-d"], allow_many=True)
        with self.assertRaises(SystemExit):
            self.m.purge()
        self.assertEqual(len(list(self.m.TRASH_DIR.iterdir())), 1, "未确认时不能清空")

    def test_purge_frees_space(self):
        self.make_folder("task-e", {"big.bin": 2048})
        self.m.perform(self.root, "trash", ["task-e"], allow_many=True)
        result = self.m.purge(confirm=True)
        self.assertEqual(result["freed"], 2048)
        self.assertEqual(list(self.m.TRASH_DIR.iterdir()), [])

    # ---------- 演示模式 ----------

    def test_demo_scan_returns_samples(self):
        items = self.m.scan(self.root, demo=True)
        self.assertEqual(len(items), len(self.m.DEMO_ITEMS))
        self.assertTrue(all("示例任务" in i["task"] for i in items))
        self.assertTrue(all(i["path"].startswith("/Users/demo/") for i in items))


    # ---------- 修复回归 ----------

    def test_top_files_skips_node_modules(self):
        """文件明细不能把依赖包里的文件混进「最大的文件」。"""
        self.make_folder("proj", {"src/a.js": 10, "node_modules/pkg/huge.js": 5000})
        files = self.m.top_files(self.root / "proj", 5)
        rels = [f["rel"].replace("\\", "/") for f in files]
        self.assertTrue(all("node_modules" not in r for r in rels), rels)
        self.assertTrue(any(r.endswith("a.js") for r in rels), rels)

    def test_restore_rejects_tampered_record(self):
        """历史记录被改成工作区外的路径时，还原必须拒绝。"""
        self.make_folder("tamper")
        self.m.perform(self.root, "trash", ["tamper"], allow_many=True)
        records = self.m.load_history()
        records[0]["path"] = str(self.tmp / "elsewhere" / "tamper")

        with open(self.m.HISTORY_FILE, "w", encoding="utf-8") as fh:
            for rec in records:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

        result = self.m.restore(records[0]["id"])
        self.assertFalse(result["ok"], "越界路径必须被拒绝")
        self.assertFalse((self.tmp / "elsewhere" / "tamper").exists())

    def test_purge_older_uses_deletion_time(self):
        """--older 应按删除时间判断，而不是文件自身的修改时间。"""
        self.make_folder("recent-delete")
        self.m.perform(self.root, "trash", ["recent-delete"], allow_many=True)

        rec = self.m.load_history()[0]
        long_ago = time.time() - 90 * 86400
        os.utime(rec["trash"], (long_ago, long_ago))  # 内容看起来很旧，但刚刚才删

        result = self.m.purge(older_days=7, confirm=True)
        self.assertEqual(result["removed"], [], "刚删除的项目不应被 --older 清掉")
        self.assertEqual(len(list(self.m.TRASH_DIR.iterdir())), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
