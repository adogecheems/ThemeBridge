# SPDX-License-Identifier: GPL-3.0-or-later
"""只读核对联合计划、原构建、各案末轮和补测重试链。"""
from hashlib import sha256
import re
import subprocess

from themebridge.core import theme_name
from .. import settled_replay
from ..frame_changes import review_changes
from ..workspace import joint, matrix, review
from ..workspace.exercise import plan, report
from ..workspace.exercise.__main__ import load_plan
from ..workspace.replay.session import FRONTENDS, ROOT, WORKSPACE, fingerprint
from ..workspace.spec.validate import read_json, require
from . import arrows
from .diagnostics import review_gaps
from .interactions import review_tab


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify_build(stamp, artifacts):
    """复核程序可以单独演进。量尺、样例和核心库必须仍与受测版本一致。"""
    commit = stamp["commit"]
    require(re.fullmatch("[0-9a-f]{40}", commit), "受测提交无效")
    command = ["git", "diff", "--quiet", commit, "--", "tools/visual/workspace", "tools/visual/compare.py",
               "tools/visual/consistency.py", "tools/visual/x11.py", "tokens.json", "themebridge"]
    require(subprocess.run(command, cwd=ROOT).returncode == 0, "需回到受测版本的样例、量尺和核心库", commit)
    require(stamp["workspace"] == fingerprint(WORKSPACE) and stamp["core"] == fingerprint(ROOT/"themebridge"),
            "工作区或核心库指纹不符")
    require((artifacts/"bundle").is_dir(), "缺少原构建的 bundle 目录")
    common = dict(bundle=fingerprint(artifacts/"bundle"), spec=fingerprint(WORKSPACE/"spec"))
    for framework, folder in FRONTENDS.items():
        expected = dict(common, frontend=fingerprint(WORKSPACE/folder))
        if folder in ("widgets", "quick"):
            host = artifacts/"workspace"/folder/("host" if folder == "quick" else framework)
            record = read_json(host.with_suffix(".build.json"))
            expected["executable"] = digest(host)
            require(record["source"] == expected["frontend"] and record["executable"] == expected["executable"]
                    and record["compiler"], framework, "宿主与样例源码或二进制不符")
        require(stamp["builds"][framework] == expected, framework, "原构建与联合计划不符")


def register(runs, run):
    require(isinstance(run, str) and run and run not in runs, str(run), "运行编号无效或重复")
    runs.add(run)


def plain_files(folder):
    require(folder.resolve() == folder.absolute() and not any(p.is_symlink() for p in folder.iterdir()
            if p.suffix in (".json", ".png")), str(folder), "不能以链接替换本轮证据")


SPECIAL = ("files", "editor")


def special_case(section, folder, case, stamp):
    """专项有各自的输入协议，复用原图、会话、实际输入与结果的全套复核。"""
    marker = folder.with_name(folder.name + "-error.json")
    require(not marker.exists() and not marker.is_symlink(), "专项有失败标记")
    path = folder/"result.json"
    original = digest(path)
    joint.inspect(section, folder, case, stamp)
    data = read_json(path)
    require(digest(path) == original and data["options"] == case, "专项复核期间结果或入参改变")
    return data


def verify_settled(root, folder, case, stamp, data):
    """允许从另一工作树只读复核。只采用复核工具自带的驱动，不执行证据目录的程序。"""
    script = settled_replay.SCRIPT.name
    if not ("controller" in data or "settled" in data or (folder/"controller.json").exists()
            or (folder/script).exists()):
        return None
    require(folder.parent == root/"cases"/matrix.case_key(case), "补采目录与计划不符")
    identity = settled_replay.check_files(folder, case, stamp)
    require(data["controller"] == identity and read_json(root/"build.json") == stamp
            and read_json(folder/"request.json") == case, "补采报告、原构建或请求不符")
    require(read_json(folder/"exit.json") == dict(status=0, resultSha256=digest(folder/"result.json"),
                                                  run=data["run"]), "补采退出记录不符")
    settled_replay.verify_steps(folder, data)
    return identity["sha256"]


def replay(root, cases, stamp, runs, consume, *, section="matrix"):
    """仅末轮完整并通过逐帧复核的案可提供状态。失败记录保留，绝不回退。"""
    require(section in (*joint.MATRICES, *SPECIAL), "未知回放专项")
    special = section in SPECIAL
    rows = {}
    for key, case in cases.items():
        row = rows[key] = dict(attempts=[], status="not-run")
        try:
            attempts = matrix.attempt_paths(root, key)
            row["attempts"] = [p.name for p in attempts]
            if not attempts:
                continue
            folder = attempts[-1]
            if folder.is_dir():
                plain_files(folder)
            data = (special_case(section, folder, case, stamp) if special
                    else matrix.verify_case(folder, case, stamp))
            expected = "Default" if case["native"] else theme_name(case["accent"], case["scheme"] == "prefer-dark",
                                                                  case["style"])
            require(data["environment"]["theme"] == expected, key, "主题不符")
            if not special:
                require(data.get("timingVersion") == 1, key, "计时版本不符")
            register(runs, data["run"])
            if not special:
                driver = verify_settled(root, folder, case, stamp, data)
                if driver:
                    row["controller"] = driver
                changes = review_changes(folder, data)
                row["changes"] = dict(status=changes["status"], pairs=[
                    pair for pair in changes["pairs"] if pair["status"] != "pass" or pair["same"]])
                if changes["status"] == "review":
                    # 先保留原始记录和待查原因。不能用另一轮或其他来源替换待查的画面。
                    row.update(status="review", frames=len(data["steps"]), run=data["run"], eligible=False)
                    continue
                require(changes["status"] == "pass", key, "原图缺失、画面未更新或布局尚未完成")
            # 原生窗口和系统高对比度单独复核，不能为受管变体补足状态。
            eligible = not (case["native"] or case["high_contrast"])
            if eligible:
                require(all(step["load"]["managed"] for step in data["steps"]), key, "窗口未受管")
                checks = {} if special else review.review(folder, data)
                consume(folder, data, checks)
            row.update(status="audited", frames=len(data["steps"]), run=data["run"], eligible=eligible)
        except joint.FAILURES as exc:
            row.update(status="error", error=str(exc))
    return rows


def retry_spec(spec, identity, stamp_path, rows, summary, errors_only, size):
    """用已复核的原始结果重建 exercise retry，不再解码一次原图。"""
    targets = []
    for row in rows:
        flags = [flag for flag in row["missing"] if not errors_only or row["results"][flag]["status"] == "error"]
        if flags:
            fields = {name: row[name] for name in ("framework", "layout", "page", "object")}
            targets.append(dict(fields, states=flags))
    origin = dict(planSha256=identity, buildSha256=digest(stamp_path),
                  commit=read_json(stamp_path)["commit"], audited=summary["audited"], errorsOnly=errors_only)
    return dict(spec, retryOf=origin, batchSize=size, batches=plan.batches(targets, size))


def controller(root, plan_digest):
    """只读原文，绝不导入或运行补采目录中的脚本。"""
    marker, script = root/"controller.json", root/"state_followup.py"
    require(not marker.is_symlink() and not script.is_symlink(), str(root), "输入程序或记录不能是链接")
    if not marker.exists():
        require(not script.exists(), str(root), "输入程序缺少所属记录")
        return None
    require(marker.is_file() and script.is_file(), str(root), "缺少补采输入程序原文或记录")
    expected = dict(version=1, script=script.name, sha256=digest(script), planSha256=plan_digest)
    check_controller(read_json(marker), expected, root)
    return expected


def check_controller(record, expected, location):
    require(isinstance(record, dict) and type(record.get("version")) is int and record == expected,
            str(location), "补采输入程序、计划或批次记录不符")


def exercises(roots, stamp, runs):
    """按参数次序读各计划。可独立按框架分批，也可把旧批次错误逐级重试。"""
    seen = {}
    options = None
    for root in roots:
        plain_files(root)
        spec, identity = load_plan(root)
        driver = controller(root, identity)
        if options is None:
            options = spec["options"]
        require(options == spec["options"], str(root), "补测环境不一致")
        if "retryOf" in spec:
            origin = spec["retryOf"]
            source = seen.get(origin["planSha256"])
            require(source and type(origin["errorsOnly"]) is bool, str(root), "重试前须传入对应原计划")
            expected = retry_spec(*source, origin["errorsOnly"], spec["batchSize"])
            require(expected == spec, str(root), "重试与原始批次复核结果不符")
        path = root/"build.json"
        if path.exists():
            frameworks = {batch["framework"] for batch in spec["batches"]}
            expected = dict(stamp, builds={key: stamp["builds"][key] for key in frameworks})
            require(read_json(path) == expected, str(root), "补测与联合构建不一致")
        else:
            require(not (root/"batches").exists(), str(root), "补测缺少构建身份")
        batches = root/"batches"
        originals = {}
        if batches.exists():
            allowed = {f"{index:04d}" for index in range(len(spec["batches"]))}
            require(batches.resolve() == batches.absolute(), str(batches), "不跟随批次目录链接")
            for folder in batches.iterdir():
                require(folder.name in allowed and folder.is_dir(), str(folder), "计划以外的批次或失败标记")
                plain_files(folder)
                result = folder/"result.json"
                if result.is_file():
                    originals[result] = digest(result)
        rows, summary = report.collect(root, spec, stamp)
        by_batch = {}
        for row in rows:
            by_batch.setdefault(row["batch"], []).append(row)
        for index in range(len(spec["batches"])):
            location = f"batches/{index:04d}"
            folder = root/location
            result = folder/"result.json"
            directed = driver is not None and arrows.requested(spec["batches"][index])
            if directed and location in summary["errors"]:
                for row in by_batch[location]:
                    row["arrows"] = row["results"]
            if result not in originals:
                require(not result.exists() and (not folder.exists() or location in summary["errors"]),
                        str(folder), "复核时出现新批次")
                continue
            try:
                data = read_json(result)
            except (ValueError, OSError):
                if location in summary["errors"]:
                    continue
                raise
            require(digest(result) == originals[result], str(folder), "复核期间批次记录改变")
            # 失败记录可在输入程序接手前中断。只要声明了控制器，就必须能追溯到本计划。
            if isinstance(data, dict) and "controller" in data:
                check_controller(data["controller"], driver, folder)
            elif driver and (location not in summary["errors"] or isinstance(data, dict) and data.get("complete")):
                raise ValueError(f"{folder} 缺少补采输入程序记录")
            if location in summary["errors"]:
                continue
            register(runs, data["run"])
            if directed:
                arrows.review(data, by_batch[location])
                continue
            require("navigation" not in data, str(folder), "方向键标识与批次目标不符")
            for row in by_batch[location]:
                if not hasattr(report, "tab_review"):
                    review_tab(data["frames"], row)
                review_gaps(data["frames"], row)
        require(controller(root, identity) == driver and digest(root/"plan.json") == identity,
                str(root), "复核期间输入程序或计划改变")
        if path.exists():
            seen[identity] = spec, identity, path, rows, summary
        yield root, rows, dict(summary, planSha256=identity, options=options, controller=driver,
                               retryOf=spec.get("retryOf"))
