# SPDX-License-Identifier: GPL-3.0-or-later
"""隔离采集普通按钮悬停与开关切换，按实际时间和两端的原始图像复核每一帧。"""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path

from themebridge import core
from themebridge.engines import REGISTRY, available_frameworks
from themebridge.preview import write_preview_selection
from . import check
from .cases import Case, check_kirigami
from .compare import read_image


def motion(folder, control):
    def image(frame):
        return read_image(frame, 1).get_data().cast("I").tolist()

    before = image(folder / f"{control}-before.png")
    captures = {}
    for phase in ("first", "middle", "late", "end"):
        frame, = folder.glob(f"{control}-{phase}-*.png")
        captures[phase] = (int(frame.stem.split("-")[-1]), image(frame))
    end = captures["end"][1]

    def distance(a, b):
        return sum(abs(((x >> n) & 255) - ((y >> n) & 255))
                   for x, y in zip(a, b) if x != y for n in (0, 8, 16))

    full = distance(before, end)
    if full < 1500:
        raise ValueError(f"{folder} {control} 输入未产生可测反馈")
    return {phase: dict(ms=elapsed, fromStart=distance(pixels, before), toEnd=distance(pixels, end))
            for phase, (elapsed, pixels) in captures.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--framework", choices=REGISTRY, nargs="+")
    args = parser.parse_args()
    home, root = Path.home(), args.output.absolute()
    frameworks = tuple(dict.fromkeys(args.framework or available_frameworks(core.BUNDLE)))
    check.prepare_output(home, root)
    check.compile_probes(home, frameworks)
    os.environ["TB_VISUAL_TRANSITIONS"] = "1"
    source = json.loads((core.ROOT / "tests/fixtures/lakeside.tbtheme").read_text())
    report, errors, finals = {}, [], {}
    for name, button, switch, enabled in (
            ("legacy", None, None, True), ("slow", 800, 800, True), ("button-off", 0, 800, True),
            ("switch-off", 800, 0, True), ("system-off", 800, 800, False)):
        data = deepcopy(source)
        data.update(id="motion-" + name, name="过渡检查 " + name)
        controls = data["defaults"]["controls"]
        controls["button"].update(outerShadow={
            "light": dict(color="#ff0000", opacity=80, x=1, y=3, blur=3)})
        if button is not None:
            controls["button"]["transition"] = button
            controls["switch"] = {"transition": switch}
        path = root / (data["id"] + ".tbtheme")
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
        core.import_theme(path)
        scene = Case(name, "user-" + data["id"] + "-water")
        theme = core.prepare_theme(core.BUNDLE, home / "preview", "teal", False, scene.style)
        write_preview_selection(home / "preview", scene.style)
        check.settings(home, "teal", False, theme.name, False, animations=enabled)
        for framework in frameworks:
            key = f"{name}/{framework}"
            folder = root / key
            print(key, flush=True)
            info = check.run_probe(home, framework, folder, scene, "teal", False, 1, theme, False, False)
            if framework == "kirigami":
                check_kirigami(info)
            if not scene.expected(framework, theme.name, False, fields=True).items() <= info.items():
                raise ValueError(f"{key} 加载异常 {info}")
            report[key] = dict(probe=info)
            for control, duration in (("button", button), ("switch", switch)):
                trace = motion(folder, control)
                report[key][control] = trace
                if trace["first"]["ms"] > 120 or trace["middle"]["ms"] > 300:
                    errors.append(f"{key}/{control} 采集超时")
                # 原有主题终态同时证明系统或单控件关动画时没有丢失光影、色板等声明。
                last = next(folder.glob(control + "-end-*.png"))
                pixels = read_image(last, 1).get_data().tobytes()
                if key.startswith("legacy/"):
                    finals[framework, control] = pixels
                elif finals[framework, control] != pixels:
                    errors.append(f"{key}/{control} 与既有模板终态不同")
                if control == "button":
                    image = read_image(last, 1)
                    value = image.get_data().cast("I")[54 * image.get_width() + 94]
                    if (value >> 16 & 255) - (value >> 8 & 255) < 100:
                        errors.append(f"{key} 外阴影消失")
                if duration is None:
                    if trace["late"]["toEnd"]:
                        errors.append(f"{key}/{control} 缺省时序异常")
                elif duration and enabled:
                    for state in ("middle", "late"):
                        if not trace[state]["fromStart"] or not trace[state]["toEnd"]:
                            errors.append(f"{key}/{control} {state} 缺少中间反馈")
                elif any(trace[state]["toEnd"] for state in ("first", "middle", "late")):
                    errors.append(f"{key}/{control} 关闭动画后首帧未到终态")
            (root / "results.json").write_text(json.dumps(dict(results=report, errors=errors),
                                                         indent=2, ensure_ascii=False))
    print(f"采集 {len(report)} 组，异常 {len(errors)} 项")
    for error in errors:
        print(error)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
