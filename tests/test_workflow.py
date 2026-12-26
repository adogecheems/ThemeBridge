# SPDX-License-Identifier: GPL-3.0-or-later
"""在临时目录中检查迭代看板和本地发布条件。"""
from collections import Counter
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.check_workflow import LIMIT, check_board, check_release


HEADER = """| 编号 | 优先级 | 状态 | 负责人 | 用户结果与验收条件 | 证据或下一步 |
|---|---|---|---|---|---|
"""


def row(number, state="进行中", owner="维护者", priority="P1", evidence="复核预览"):
    return f"| TB-{number} | {priority} | {state} | {owner} | 可切换主题 | {evidence} |\n"


class ProjectBoardTests(unittest.TestCase):
    def test_board_and_history(self):
        _, errors = check_board(Path(__file__).resolve().parents[1])
        self.assertEqual(errors, [], "\n".join(errors))


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.board = self.root / "AGENTS.md"
        self.archive = self.root / "docs/iterations/01.md"
        self.archive.parent.mkdir(parents=True)

    def test_limit_counts_review_and_blocked_but_excludes_archive(self):
        self.archive.write_text(HEADER + row(10, "完成", evidence="测试通过"))
        states = ["待办", "就绪", "完成", "待验证", "阻塞"] + ["进行中"] * (LIMIT - 2)
        rows = "".join(row(i, state) for i, state in enumerate(states, 11))
        self.board.write_text(HEADER + rows)
        self.assertEqual(check_board(self.root), (Counter(states), []))
        self.board.write_text(HEADER + rows + row(11 + len(states)))
        _, errors = check_board(self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn(f"在制超过 {LIMIT} 项", errors[0])

    def test_empty_board_or_invalid_fields(self):
        for entry in ("", row("X"), row(10, "未知"), row(10, priority="P3"),
                      row(10, evidence=""), row(10, "完成", evidence=""),
                      row(10) + "\n" + row(11), row(10, evidence="多余 | 列")):
            with self.subTest(entry=entry):
                self.board.write_text(HEADER + entry)
                self.assertTrue(check_board(self.root)[1])

    def test_started_tasks_require_owner(self):
        for state in ("进行中", "待验证", "阻塞", "完成"):
            with self.subTest(state=state):
                self.board.write_text(HEADER + row(10, state, owner="—"))
                self.assertTrue(check_board(self.root)[1])

    def test_open_p0_prevents_release_only(self):
        self.board.write_text(HEADER + row(10, "待验证", priority="P0"))
        self.assertEqual(check_board(self.root)[1], [])
        self.assertTrue(check_board(self.root, release=True)[1])
        self.board.write_text(HEADER + row(10, "完成", priority="P0", evidence="测试通过"))
        self.assertEqual(check_board(self.root, release=True)[1], [])

    def test_markdown_outer_pipes_are_optional(self):
        blocked = row(11, "阻塞", priority="P0").strip("| \n")
        self.board.write_text(HEADER + row(10) + blocked)
        counts, errors = check_board(self.root)
        self.assertEqual(errors, [])
        self.assertEqual(counts["阻塞"], 1)
        self.assertTrue(check_board(self.root, release=True)[1])

    def test_duplicate_ids_and_unfinished_archive(self):
        self.board.write_text(HEADER + row(10) + row(10))
        self.assertTrue(check_board(self.root)[1])
        self.board.write_text(HEADER + row(10))
        for entry in (row(10, "完成"), row(11, "待验证")):
            with self.subTest(entry=entry):
                self.archive.write_text(HEADER + entry)
                self.assertTrue(check_board(self.root)[1])


class ReleaseTests(unittest.TestCase):
    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        # 从 Git 钩子运行时也不继承外部仓库、暂存区和用户配置。
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.git("init", "-b", "main")
        (self.root / "CHANGELOG.md").write_text("# 变更记录\n\n## 未发布\n\n## 0.1.0\n\n## 0.0.1\n")
        self.git("add", "CHANGELOG.md")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-m", "初始化")

    def test_only_latest_numeric_heading_matches(self):
        self.assertEqual(check_release(self.root, "0.1.0"), [])
        for version in ("0.0.1", "0.2.0", "v0.1.0"):
            with self.subTest(version=version):
                self.assertTrue(check_release(self.root, version))

    def test_dirty_tree(self):
        (self.root / "notes.md").touch()
        self.assertTrue(check_release(self.root, "0.1.0"))
        self.git("add", "notes.md")
        self.assertTrue(check_release(self.root, "0.1.0"))

    def test_existing_tag(self):
        self.git("tag", "v0.1.0")
        self.assertTrue(check_release(self.root, "0.1.0"))

    def test_wrong_branch(self):
        self.git("switch", "-c", "feature")
        self.assertTrue(check_release(self.root, "0.1.0"))
