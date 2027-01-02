# SPDX-License-Identifier: GPL-3.0-or-later
"""在一次性副本中改变宿主导航的初始间距，先证明干预有效，再核对接管结果。"""
import argparse
from copy import deepcopy
from hashlib import sha256
import itertools
from pathlib import Path
import shutil
import subprocess
import sys

import cairo

from .navigation_check import LAYOUTS, plan
from .workspace.replay.audit import audit
from .workspace.replay.session import FRONTENDS, ROOT, fingerprint, run_case, write

# 四套前端在对象创建时受到相同的干扰。原始样例、引擎、主题和操作均不改动。
SPACING = 13
SOURCES = {
    "gtk3/preferences.py": [('        for prefix, group in (("nav", horizontal), ("stacked", vertical)):\n',
                             "            group.set_spacing({})\n")],
    "gtk4/preferences.py": [('        for prefix, group in (("nav", horizontal), ("stacked", vertical)):\n',
                             "            group.set_spacing({})\n")],
    "widgets/settings.h": [("    auto nav = new Navigation;\n", "    nav->setSpacing({});\n"),
                           ("    auto stacked = new Navigation;\n", "    stacked->setSpacing({});\n")],
    "quick/SettingsForm.qml": [("            contentItem: ColumnLayout {\n", "                spacing: {}\n"),
                               ("                    Layout.alignment: Qt.AlignLeft\n", "                    spacing: {}\n")],
}


def perturb(name, source):
    for line, extra in SOURCES[name]:
        if source.count(line) != 1:
            raise ValueError(f"请复查 {name} 宿主结构")
        source = source.replace(line, line + extra.format(SPACING))
    return source


def prepare(host):
    host.mkdir(parents=True)
    for name in ("tools", "themebridge", "engines/themebridge-gtk/navigation", "builtins",
                 "tests/fixtures", "build/bundle", "build/workspace/quick"):
        shutil.copytree(ROOT / name, host / name, symlinks=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copyfile(ROOT / "tokens.json", host / "tokens.json")
    workspace = host / "tools/visual/workspace"
    for name in SOURCES:
        path = workspace / name
        path.write_text(perturb(name, path.read_text()))
    subprocess.run([workspace / "widgets/build"], cwd=host, check=True)


def cases():
    # 内置主题也能自动接管导航。两侧由同一导入路径选择，只切换主题中的导航声明。
    for key, options in plan(1, False, False, False, False, personal="sparse").items():
        if not key.startswith("standard/"):
            continue
        options.pop("navigationProbe")
        for mode in ("original", "managed"):
            request = deepcopy(options)
            theme = request["catalogSource"]["theme"]
            del theme["variants"]["wide"]
            if mode == "original":
                controls = theme["defaults"]["controls"]
                del controls["navigation"]
                if not controls:
                    del theme["defaults"]["controls"]
            yield f"{mode}/{options['framework']}/{options['layout']}", request


def collect(root):
    for key, options in cases():
        try:
            run_case(options, root / key)
            print(key, "已执行", flush=True)
        except (RuntimeError, ValueError, OSError) as error:
            print(key, str(error), file=sys.stderr, flush=True)


def digest(image, rect):
    x, y, w, h = map(round, rect)
    if min(x, y) < 0 or min(w, h) <= 0 or x+w > image.get_width() or y+h > image.get_height():
        raise ValueError("导航项不完整")
    pixels, stride = image.get_data(), image.get_stride()
    result = sha256()
    for j in range(y, y+h):
        start = j*stride+x*4
        result.update(pixels[start:start+w*4])
    return result.hexdigest()


def read(folder, options, identity):
    report = audit(folder)
    if report["options"] != options or any(report["build"].get(k) != v for k, v in identity.items()):
        raise ValueError("实测宿主、构建或操作条件不符")
    steps = {item["step"]: item for item in report["steps"]}
    readings = {}
    for name, prefix in (("horizontal", "nav"), ("vertical", "stacked"), ("network", "stacked")):
        step = steps[name]
        objects = step["state"]["objects"]
        first, second = (objects[f"{prefix}.{i}"] for i in ("general", "network"))
        a, b = first["rect"], second["rect"]
        gap = b[1]-a[1]-a[3] if name == "horizontal" else b[0]-a[0]-a[2]
        row = second if name == "network" else first
        image = cairo.ImageSurface.create_from_png(str(folder / step["screenshot"]))
        readings[name] = dict(gap=gap, first=a, second=b, ink=digest(image, row["rect"]),
                              details={k: row.get(k) for k in ("hit", "icon", "text", "baseline", "states")})
    readings["form"] = {k: steps["network"]["state"]["objects"][k]["rect"]
                        for k in ("apply", "cancel", "connections", "protocol")}
    return readings


def differences(data):
    base, changed = data["base"], data["changed"]
    problems = []
    for name in ("horizontal", "vertical"):
        if base["original"][name]["gap"] == changed["original"][name]["gap"]:
            problems.append(f"{name} 未接管时干预无效")
    for name, reading in base["managed"].items():
        if reading != changed["managed"][name]:
            problems.append(f"{name} 接管后仍受宿主影响")
    return problems


def identity(home, framework, shared):
    folder = FRONTENDS[framework]
    result = dict(shared[home], frontend=fingerprint(home / "tools/visual/workspace" / folder))
    if folder in ("quick", "widgets"):
        binary = home / "build/workspace" / folder / ("host" if folder == "quick" else framework)
        result.update(executable=sha256(binary.read_bytes()).hexdigest())
    return result


def review(root):
    host = root / "changed"
    workspace = Path("tools/visual/workspace")
    shared = {home: dict(bundle=fingerprint(home / "build/bundle"),
                         spec=fingerprint(home / workspace / "spec")) for home in (ROOT, host)}
    for folder in set(FRONTENDS.values()):
        def sources(home):
            return {p.relative_to(home / workspace).as_posix(): p.read_bytes()
                    for p in (home / workspace / folder).rglob("*")
                    if p.is_file() and "__pycache__" not in p.parts}
        expected = sources(ROOT)
        for name in SOURCES.keys() & expected.keys():
            expected[name] = perturb(name, expected[name].decode()).encode()
        if expected != sources(host):
            raise ValueError(f"{folder} 与预定干预不符")
    options = dict(cases())
    rows, failed = {}, {}
    for framework, layout in itertools.product(FRONTENDS, LAYOUTS):
        key = f"{framework}/{layout}"
        readings = rows[key] = {}
        try:
            for side, home, output in (("base", ROOT, root / "base"), ("changed", host, host / "build/hosts")):
                readings[side] = {}
                for mode in ("original", "managed"):
                    case = f"{mode}/{key}"
                    expected = identity(home, framework, shared)
                    if side == "changed":
                        original = identity(ROOT, framework, shared)
                        allowed = {"frontend", "executable"} if FRONTENDS[framework] == "widgets" else {"frontend"}
                        if {k for k in expected if original.get(k) != expected[k]} != allowed:
                            raise ValueError("未能分离宿主改动和引擎变化")
                    readings[side][mode] = read(output / case, options[case], expected)
            errors = differences(readings)
            if errors:
                failed[key] = errors
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, cairo.Error) as exc:
            failed[key] = [str(exc)]
    return dict(measurements=rows, failures=failed, passed=len(rows)-len(failed), planned=len(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--audit", action="store_true")
    args = parser.parse_args()
    root = args.output.resolve()
    if (ROOT / "build").resolve() not in root.parents:
        parser.error("需在工作树 build/ 下指定独立目录")
    if not args.audit:
        root.mkdir(parents=True)
        host = root / "changed"
        prepare(host)
        collect(root / "base")
        subprocess.run([sys.executable, "-B", "-c", "from tools.visual.navigation_host import collect, ROOT; "
                        "collect(ROOT / 'build/hosts')"], cwd=host, check=True)
    result = review(root)
    write(root / "host.json", result)
    print(f"隔离宿主对照 {result['passed']}/{result['planned']}")
    return int(bool(result["failures"]))


if __name__ == "__main__":
    sys.exit(main())
