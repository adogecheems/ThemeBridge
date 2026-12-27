#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""只读检查项目看板、历史编号和发布前的 Git 状态。"""
import argparse
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
HEADER = ["编号", "优先级", "状态", "负责人", "用户结果与验收条件", "证据或下一步"]
STATES = ("待办", "就绪", "进行中", "待验证", "阻塞", "完成")
ACTIVE = ("进行中", "待验证", "阻塞")
LIMIT = 16


def check_board(root, *, release=False):
    board = root / "AGENTS.md"
    counts, seen, errors = Counter(), {}, []
    for path in [board, *sorted((root / "docs/iterations").glob("*.md"))]:
        in_table = False
        rows = 0
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            line = line.strip()
            if "|" not in line:
                in_table = False
                continue
            content = line.removeprefix("|").removesuffix("|")
            fields = [cell.strip() for cell in re.split(r"(?<!\\)\|", content)]
            if fields == HEADER:
                in_table = True
                continue
            where = f"{path.relative_to(root)}:{number}"
            if not in_table:
                if fields[0].startswith("TB-"):
                    errors.append(f"{where} 任务行须紧跟六列表头或上一行任务")
                continue
            if all(re.fullmatch(r":?-{3,}:?", cell) for cell in fields):
                continue

            if len(fields) != len(HEADER):
                errors.append(f"{where} 需要六列")
                continue
            rows += 1
            key, priority, state, owner, result, evidence = fields
            if (not re.fullmatch(r"TB-[0-9]+", key) or priority not in ("P0", "P1", "P2")
                    or state not in STATES):
                errors.append(f"{where} 检查编号、优先级或状态")
            if key in seen:
                errors.append(f"{where} {key} 与 {seen[key]} 重复")
            seen[key] = where
            if not owner or (state in (*ACTIVE, "完成") and owner in ("—", "-")):
                errors.append(f"{where} {key} 缺少负责人")
            if result in ("", "—", "-") or evidence in ("", "—", "-"):
                errors.append(f"{where} {key} 请写明验收条件和证据或下一步")
            if path == board:
                counts[state] += 1
                if release and priority == "P0" and state != "完成":
                    errors.append(f"{where} {key} 是未解决的 P0 问题")
            elif state != "完成":
                errors.append(f"{where} {key} 未完成，不能归档")
        if not rows:
            errors.append(f"{path.relative_to(root)} 未找到六列任务表中的任务")

    if sum(counts[state] for state in ACTIVE) > LIMIT:
        errors.append(f"在制超过 {LIMIT} 项，暂停拉取，优先验收、返工和解阻")
    return counts, errors


def check_release(root, version):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    errors = []
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        return ["发布版本应为三段数字，例如 0.1.0"]
    log = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    latest = re.search(r"^## ([0-9]+\.[0-9]+\.[0-9]+)\s*$", log, re.MULTILINE)
    if not latest or latest[1] != version:
        errors.append(f"CHANGELOG.md 的最新版本标题应为“## {version}”")
    if git("branch", "--show-current") != "main":
        errors.append("请在 main 上核对待发布的提交")
    if git("status", "--porcelain", "--untracked-files=all"):
        errors.append("工作区或暂存区有未提交的改动")
    if git("tag", "--list", f"v{version}"):
        errors.append(f"标签 v{version} 已存在，不能覆盖")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", action="store_true", help="额外检查 P0、版本记录、分支、工作区和标签")
    args = parser.parse_args()
    try:
        counts, errors = check_board(ROOT, release=args.release)
        total = sum(counts[state] for state in ACTIVE)
        print("，".join([f"在制 {total}/{LIMIT}", *(f"{s} {counts[s]}" for s in STATES)]))
        if args.release:
            sys.path.insert(0, str(ROOT))
            from themebridge import __version__
            errors.extend(check_release(ROOT, __version__))
    except (OSError, subprocess.CalledProcessError) as exc:
        errors = [f"无法完成检查，{exc}"]
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
