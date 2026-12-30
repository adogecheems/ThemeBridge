# SPDX-License-Identifier: GPL-3.0-or-later
"""只读核对联合计划、原构建、各案末轮和补测重试链。"""
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import re
import subprocess

from themebridge.core import theme_name
from .. import settled_replay, state_followup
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


def ordered(worker, inputs, jobs):
    """按提交顺序返回。限制在途原始记录数量，避免把全部帧留在内存。"""
    require(type(jobs) is int and 1 <= jobs <= 4, "复核进程数须在 1 至 4 之间")
    if jobs == 1:
        yield from map(worker, inputs)
        return
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        pending = deque()
        for item in inputs:
            pending.append(pool.submit(worker, item))
            if len(pending) >= 2 * jobs:
                yield pending.popleft().result()
        while pending:
            yield pending.popleft().result()


def inspect_case(request):
    """仅解码和复核一个案，不修改跨案的进程编号表及覆盖表。"""
    root, key, case, stamp, section = request
    special = section in SPECIAL
    run, payload = (), None
    row = dict(attempts=[], status="not-run")
    try:
        attempts = matrix.attempt_paths(root, key)
        row["attempts"] = [p.name for p in attempts]
        if not attempts:
            return key, row, run, payload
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
        run = (data["run"],)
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
                return key, row, run, payload
            require(changes["status"] == "pass", key, "原图缺失、画面未更新或布局尚未完成")
        # 原生窗口和系统高对比度单独复核，不能为受管变体补足状态。
        eligible = not (case["native"] or case["high_contrast"])
        if eligible:
            require(all(step["load"]["managed"] for step in data["steps"]), key, "窗口未受管")
            checks = {} if special else review.review(folder, data)
            payload = (folder, data, checks)
        row.update(status="audited", frames=len(data["steps"]), run=data["run"], eligible=eligible)
    except joint.FAILURES as exc:
        row.update(status="error", error=str(exc))
    return key, row, run, payload


def replay(root, cases, stamp, runs, consume, *, section="matrix", jobs=1):
    """仅末轮完整并通过逐帧复核的案可提供状态。失败记录保留，绝不回退。"""
    require(section in (*joint.MATRICES, *SPECIAL), "未知回放专项")
    inputs = ((root, key, case, stamp, section) for key, case in cases.items())
    rows = {}
    for key, row, run, payload in ordered(inspect_case, inputs, jobs):
        try:
            # 含错误或待核的轮次同样占用已读到的运行编号。
            if run:
                register(runs, *run)
            if payload:
                consume(*payload)
        except joint.FAILURES as exc:
            row = dict(attempts=row["attempts"], status="error", error=str(exc))
        rows[key] = row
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


def window_manager(root, spec, identity, driver, managed):
    """独立的窗口管理器环境仅用于复核失活，不补入普通采集的统计。"""
    marker = root/"wm.json"
    require(not marker.is_symlink(), str(root), "窗口管理器配置不能是链接")
    if not managed:
        require(not marker.exists(), str(root), "带窗口管理器的计划请用 --wm-exercise 单列")
        return None
    require(driver and marker.is_file(), str(root), "缺少独立输入程序或窗口管理器配置")
    config = read_json(marker)
    state_followup.check_wm_batches(spec["batches"])
    state_followup.check_wm_config(config, identity, driver["sha256"])
    return config


def inspect_plan(request):
    """预读一份原始补测计划，重试关系和跨计划的判重留给汇总进程。"""
    root, stamp, managed = request
    plain_files(root)
    spec, identity = load_plan(root)
    driver = controller(root, identity)
    config = window_manager(root, spec, identity, driver, managed)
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
    return root, spec, identity, driver, config, originals, rows, summary


def exercises(roots, stamp, runs, *, jobs=1, managed=False):
    """按参数次序读各计划。可独立按框架分批，也可把旧批次错误逐级重试。"""
    seen = {}
    options = None
    manager = None
    inputs = ((root, stamp, managed) for root in roots)
    for root, spec, identity, driver, config, originals, rows, summary in ordered(inspect_plan, inputs, jobs):
        if managed:
            signature = (config["name"], config["sha256"], config["preferences"])
            if manager is None:
                manager = signature
            require(manager == signature, str(root), "窗口管理器版本或配置不一致")
            summary["windowManager"] = config
        path = root/"build.json"
        if options is None:
            options = spec["options"]
        require(options == spec["options"], str(root), "补测环境不一致")
        if "retryOf" in spec:
            origin = spec["retryOf"]
            source = seen.get(origin["planSha256"])
            require(source and type(origin["errorsOnly"]) is bool, str(root), "重试前须传入对应原计划")
            expected = retry_spec(*source, origin["errorsOnly"], spec["batchSize"])
            require(expected == spec, str(root), "重试与原始批次复核结果不符")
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
            if not managed and isinstance(data, dict):
                require("windowManager" not in data, str(folder), "普通补测混入窗口管理器记录")
            if location in summary["errors"]:
                continue
            if managed:
                state_followup.check_wm_result(data, config)
            register(runs, data["run"])
            if directed:
                arrows.review(data, by_batch[location])
                continue
            require("navigation" not in data, str(folder), "方向键标识与批次目标不符")
            for row in by_batch[location]:
                if not hasattr(report, "tab_review"):
                    review_tab(data["frames"], row)
                review_gaps(data["frames"], row)
        require(window_manager(root, spec, identity, driver, managed) == config,
                str(root), "复核期间窗口管理器配置改变")
        require(controller(root, identity) == driver and digest(root/"plan.json") == identity,
                str(root), "复核期间输入程序或计划改变")
        if path.exists():
            seen[identity] = spec, identity, path, rows, summary
        yield root, rows, dict(summary, planSha256=identity, options=options, controller=driver,
                               retryOf=spec.get("retryOf"))
