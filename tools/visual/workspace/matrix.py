# SPDX-License-Identifier: GPL-3.0-or-later
"""先确定任务与构建，再按计划收集证据。输出目录中的文件不决定计划。"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
from itertools import product
import os
from pathlib import Path
import subprocess
import sys

import cairo

from .replay.audit import audit
from .replay.journeys import PAGES as JOURNEYS
from .replay.session import FRONTENDS, ROOT, WORKSPACE, fingerprint, private_desktop, run_case, write
from .spec import validate

CONDITIONS = ("native", "high_contrast", "large_text", "rtl", "animations", "sizes")
TRIAD = ("handoff", "file-chooser", "device-pair")
SCOPES = ("all", "core", "variants", "native", "accessibility", "journeys")


def case_key(case):
    flags = [name.replace("_", "-") for name in CONDITIONS if case[name]]
    return "/".join([case["framework"], case["layout"], case["page"] or case["scenario"],
                     "-".join([case["style"], case["accent"], case["scheme"], f'{case["scale"]}x', *flags])])


def cases_for(manifest, filters):
    """非矩阵模式按明确筛选或常用联调场景启动，矩阵模式只从既定计划取子集。"""
    matrix = filters.get("matrix")
    frameworks = [filters["framework"]] if filters.get("framework") else list(FRONTENDS)
    layouts = [filters["layout"]] if filters.get("layout") else list(manifest["layouts"])
    base = dict(style="soft", accent=filters.get("accent") or "blue", scheme="default", scale=1,
                page=None, scenario="handoff", **dict.fromkeys(CONDITIONS, False))
    if not matrix:
        for key in base:
            if filters.get(key) is not None:
                base[key] = filters[key]
        if base["page"]:
            base["scenario"] = "page"
        if base["native"]:
            if filters.get("framework") not in (None, "libadwaita"):
                raise ValueError("原生参照仅适用于 libadwaita")
            frameworks = ["libadwaita"]
            base["style"] = "standard"
        return [dict(base, framework=f, layout=l) for f, l in product(frameworks, layouts)]

    def matrix_cases():
        for framework, layout in product(frameworks, layouts):
            if matrix == "journeys":
                for name in JOURNEYS:
                    yield dict(base, framework=framework, layout=layout, scenario=name)
                continue
            common = dict(base, framework=framework, layout=layout, sizes=True)
            for scheme, scale in product(manifest["environment"]["schemes"], manifest["environment"]["scales"]):
                env = dict(common, scheme=scheme, scale=scale)
                if matrix in ("all", "core"):
                    for name in manifest["scenarios"]:
                        yield dict(env, scenario=name)
                if matrix in ("all", "variants"):
                    for style, name in product(("standard", "enhanced"), TRIAD):
                        yield dict(env, style=style, scenario=name)
                if matrix in ("all", "native") and framework == "libadwaita":
                    for name in manifest["scenarios"]:
                        yield dict(env, style="standard", scenario=name, native=True)
            if matrix in ("all", "accessibility"):
                for flag in ("high_contrast", "large_text", "rtl", "animations"):
                    yield dict(common, **{flag: True})

    result = [case for case in matrix_cases() if all(
        value is None or case[key] == value for key, value in filters.items() if key in case)]
    if not result:
        raise ValueError("指定筛选在该矩阵内没有场景")
    return result


def build_samples(frameworks):
    """按源码和二进制内容决定是否重建，不以受管插件可用推断样例可用。"""
    for folder in sorted({FRONTENDS[f] for f in frameworks} & {"widgets", "quick"}):
        source = WORKSPACE / folder
        target = ROOT / "build/workspace" / folder
        targets = sorted({"host" if folder == "quick" else f for f in frameworks if FRONTENDS[f] == folder})
        for binary in targets:
            path = target / binary
            record = target / (binary + ".build.json")
            previous = validate.read_json(record) if record.is_file() else {}
            stamp = {"source": fingerprint(source), "compiler": os.environ.get("CXX", "c++")}
            if (os.access(path, os.X_OK)
                    and previous == dict(stamp, executable=sha256(path.read_bytes()).hexdigest())):
                continue
            subprocess.run([source / "build", *([] if folder == "quick" else [binary])], cwd=ROOT, check=True)
            write(record, dict(stamp, executable=sha256(path.read_bytes()).hexdigest()))


def revision():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def identity(cases):
    cases = tuple(cases)
    folders = {f for f in FRONTENDS.values()}
    fingerprints = {key: fingerprint(WORKSPACE / key) for key in folders}
    common = dict(bundle=fingerprint(ROOT / "build/bundle"), spec=fingerprint(WORKSPACE / "spec"))
    builds = {}
    for framework in sorted({case["framework"] for case in cases}):
        folder = FRONTENDS[framework]
        builds[framework] = dict(common, frontend=fingerprints[folder])
        binary = ROOT / "build/workspace" / folder / ("host" if folder == "quick" else framework)
        if folder in ("quick", "widgets"):
            builds[framework]["executable"] = sha256(binary.read_bytes()).hexdigest()
    if any("catalogSource" in case for case in cases):
        from .replay.catalog import manifest as catalog_manifest
        first = cases[0]
        if any("catalogSource" not in case or case["catalogSource"] != first.get("catalogSource")
               or case["style"] != first["style"] or case["native"] or "navigation" in case for case in cases):
            raise ValueError("同一矩阵不能混用不同的个人主题、变体或其他来源")
        fields = catalog_manifest(first)
        for build in builds.values():
            build.update(fields)
    if any("navigation" in case for case in cases):
        from .replay.launch import navigation_manifest
        reference = None
        for case in cases:
            if "navigation" not in case:
                raise ValueError("独立设置页和普通场景不能合用构建记录")
            key = case["framework"]
            fields = navigation_manifest(case)
            contract = (fields["navigation"], fields["settingsLayout"])
            if reference is None:
                reference = contract
            elif contract != reference:
                raise ValueError("同一矩阵使用了不同的设置定义")
            builds[key].update(fields)
    return dict(commit=revision(), workspace=fingerprint(WORKSPACE),
                core=fingerprint(ROOT / "themebridge"), builds=builds)


def prepare(cases):
    frameworks = {case["framework"] for case in cases}
    flags = ["--kirigami", "on"] if "kirigami" in frameworks else []
    subprocess.run([sys.executable, "tools/build.py", "--check", *flags], cwd=ROOT, check=True)
    build_samples(frameworks)
    return identity(cases)


def get_plan(filters):
    manifest = validate.load_manifest()
    allowed = dict(matrix=SCOPES, layout=manifest["layouts"], framework=FRONTENDS, page=manifest["pages"],
                   scenario=manifest["scenarios"] | JOURNEYS)
    if "settings_variant" in filters:
        from ..navigation_check import VARIANTS
        allowed["settings_variant"] = VARIANTS
        if (filters.get("scenario") != "settings" or filters.get("native") or filters.get("matrix")
                or filters.get("page") or filters.get("style", "soft") != "soft"):
            raise ValueError("独立设置定义只用于柔和变体的设置页回放")
    allowed.update({key: manifest["environment"][key + "s"] for key in ("style", "scheme", "accent", "scale")})
    for key, value in filters.items():
        if key == "catalogSource":
            if (filters.get("native") or "style" in filters or "settings_variant" in filters
                    or filters.get("matrix") not in (None, "core", "journeys")):
                raise ValueError("个人主题须独立回放，可指定单场景、core 或 journeys")
            continue
        if (key in CONDITIONS and type(value) is bool or
                key in allowed and type(value) is (int if key == "scale" else str) and value in allowed[key]):
            continue
        raise ValueError(f"未知筛选条件 {key}")
    if filters.get("sizes") and (filters.get("matrix") == "journeys" or filters.get("scenario") in JOURNEYS):
        raise ValueError("连续操作场景在指定步骤调整窗口，不另加尺寸预演")
    cases = cases_for(manifest, filters)
    if "catalogSource" in filters:
        from .replay.catalog import imported_selection, style_key
        source = filters["catalogSource"]
        style = style_key(source)
        cases = [dict(case, style=style, catalogSource=source) for case in cases]
        imported_selection(cases[0])
    if "settings_variant" in filters:
        from ..navigation_check import THEME
        from ..navigation_profile import read_theme
        definition = dict(theme=read_theme(THEME), variant=filters["settings_variant"])
        cases = [dict(case, navigation=definition) for case in cases]
    keys = [case_key(case) for case in cases]
    if len(keys) != len(set(keys)):
        raise ValueError("计划中存在重复场景")
    return dict(version=1, spec=manifest["version"], filters=filters, cases=dict(zip(keys, cases)))


def read_plan(root):
    plan = validate.read_json(root / "plan.json")
    expected = get_plan(plan["filters"])
    if plan != expected:
        raise ValueError("原计划与清单不符，不能缩减目标或拼接场景")
    return plan


def verify_case(path, case, stamp):
    marker = path.with_name(path.name + "-error.json")
    if marker.is_symlink() or marker.exists():
        raise ValueError("本轮有失败标记，不能使用已写出的部分结果")
    report = audit(path)
    if report["options"] != case:
        raise ValueError("实际参数与计划不符")
    if report["build"] != stamp["builds"][case["framework"]]:
        raise ValueError("使用了不同的构建、清单或样例")
    return report


def attempt_paths(root, key):
    folder = root / "cases" / key
    if folder.resolve() != folder.absolute():
        raise ValueError("不跟随外部场景目录链接")
    # 若创建采集目录前就已失败，单独的错误记录仍占用该轮编号。
    paths = set()
    for entry in folder.glob("run-[0-9]*"):
        name = entry.name.removesuffix("-error.json")
        number = name[4:]
        if not number.isdigit():
            continue
        if not number.isascii() or number.startswith("0"):
            raise ValueError("原始采集编号无效")
        marker = entry.name != name
        if entry.is_symlink() or not (entry.is_file() if marker else entry.is_dir()):
            raise ValueError("原始采集目录或失败标记无效")
        paths.add(folder / name)
    return sorted(paths, key=lambda path: int(path.name[4:]))


def run_batch(root, plan, stamp, jobs):
    queue = {}
    done, failed = 0, 0
    total = len(plan["cases"])
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for key, case in plan["cases"].items():
            previous = attempt_paths(root, key)
            if previous:
                try:
                    verify_case(previous[-1], case, stamp)
                    done += 1
                    continue
                except (ValueError, RuntimeError, OSError, KeyError, TypeError, AttributeError, cairo.Error):
                    pass
            n = 1 + (int(previous[-1].name[4:]) if previous else 0)
            dest = root / "cases" / key / f"run-{n}"
            queue[pool.submit(run_case, case, dest)] = (key, dest)
        for task in as_completed(queue):
            key, dest = queue[task]
            done += 1
            try:
                report = task.result()
                if report["build"] != stamp["builds"][plan["cases"][key]["framework"]]:
                    raise ValueError("构建与计划不符")
                status = "已采集"
            except Exception as exc:
                status = f"失败，{exc}"
                failed += 1
                write(dest.parent / (dest.name + "-error.json"), dict(error=str(exc)))
            print(f"{done}/{total} {status} {key}", flush=True)
            write(root / "progress.json", dict(done=done, total=total, failed=failed))
    if identity(plan["cases"].values()) != stamp:
        raise ValueError("运行期间源码、构建或提交发生变化，不能合并采集结果")


def interactive(case):
    """手动交互只继承用户指定的显示连接，保留独立主题设置与总线。"""
    if not os.environ.get("DISPLAY"):
        raise ValueError("手动预览需要可用的 X11 或 XWayland 显示")
    with private_desktop() as (env, prefix):
        home = Path(env["HOME"])
        env["DISPLAY"] = os.environ["DISPLAY"]
        env["XAUTHORITY"] = os.environ.get("XAUTHORITY", str(Path.home() / ".Xauthority"))
        write(home / "options.json", case)
        subprocess.run([*prefix[prefix.index("dbus-run-session"):], sys.executable, "-m",
                        "tools.visual.workspace.matrix"], cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    from .replay.launch import configure
    from .replay.worker import scenario_for
    options = validate.read_json(Path.home() / "options.json")
    env, _, _ = configure(options)
    framework = options["framework"]
    page = scenario_for(validate.load_manifest(), options)["start"]
    os.execve(WORKSPACE / FRONTENDS[framework] / "run",
              ["run", "--framework", framework, "--layout", options["layout"], "--page", page,
               "--data", str(WORKSPACE / "spec/data.json"), "--state", str(Path.home() / "state.json")], env)
