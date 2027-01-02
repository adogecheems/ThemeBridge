# SPDX-License-Identifier: GPL-3.0-or-later
"""在同一底色上独立增删光影，检查真实帧的方向、边界与其他控件。"""
import argparse
from copy import deepcopy
from itertools import product
import json
from pathlib import Path

from themebridge import core
from themebridge.engines import REGISTRY, available_frameworks
from themebridge.preview import write_preview_selection
from themebridge.rules import MODES
from . import check
from .cases import Case, check_kirigami
from .compare import frames, read_image


def inputs(root):
    base = json.loads((core.ROOT / "tests/fixtures/lakeside.tbtheme").read_text())
    # 色相标记让文字与底色之外的不同效果能被独立定位。
    shadow = dict(color="#ff0000", opacity=90, x=2, y=4, blur=4)
    gradient = {"from": "#00ff00", "to": "#0000ff", "opacity": 100, "direction": "down"}
    layers = {"gradient": {"light": gradient, "dark": dict(gradient, direction="left")},
              "outerShadow": dict.fromkeys(MODES, shadow), "innerShadow": dict.fromkeys(MODES, shadow)}
    scenes = []
    for name in ("plain", *layers, "all"):
        data = deepcopy(base)
        data.update(id="lighting-" + name.lower(), name="光影检查 " + name)
        controls = data["defaults"]["controls"]
        for key, modes in layers.items():
            if name in (key, "all"):
                controls.setdefault("entry" if key == "innerShadow" else "button", {})[key] = modes
        source = root / (data["id"] + ".tbtheme")
        source.write_text(json.dumps(data, ensure_ascii=False, indent=2))
        core.import_theme(source)
        style = "user-" + data["id"] + "-water"
        scenes.append(Case(name, style))
        if name in ("plain", "all"):
            scenes.append(Case("contrast-" + name, style, contrast=True))
    return scenes


def shadow_ramp(image, scale):
    """在投影的中央衰减段逐物理行取样。深浅底色均使用红色分量与绿色分量之差。"""
    data = image.get_data().cast("I")
    ramp = []
    for y in range(56 * scale, 58 * scale):
        value = data[y * image.get_width() + 93 * scale]
        ramp.append(((value >> 16) & 255) - ((value >> 8) & 255))
    return ramp


def verify(folder, framework, scene, scale, dark):
    comparison = "contrast-plain" if scene.contrast else "plain"
    reference = folder.parent.parent / comparison / framework
    normal_only = scene.name not in ("plain", "all")
    changed = []
    for control, state in frames(framework, False, normal_only=normal_only):
        file = f"{control}-{state}.png"
        image = read_image(folder / file, scale)
        if scene.name == comparison:
            continue
        original = read_image(reference / file, scale)
        different = image.get_data().tobytes() != original.get_data().tobytes()
        expected = ((control == "button" and state != "disabled" and scene.name != "innerShadow")
                    or (control == "entry" and scene.name in ("all", "innerShadow")))
        if different != (expected and not scene.contrast):
            raise ValueError(f"{folder / file} 变化范围错误")
        if different:
            changed.append(file)

    def sample(file, x, y):
        image = read_image(folder / file, scale)
        value = image.get_data().cast("I")[y * scale * image.get_width() + x * scale]
        return tuple((value >> bits) & 255 for bits in (16, 8, 0))

    if scene.name in ("gradient", "all"):
        start, end = ((162, 36), (94, 36)) if dark else ((94, 25), (94, 47))
        for state in (("normal", "hover", "pressed", "focus") if not normal_only else ("normal",)):
            first, last = (sample(f"button-{state}.png", *point) for point in (start, end))
            if state == "pressed":
                first, last = last, first
            if first[1] - first[2] < 50 or last[2] - last[1] < 50:
                raise ValueError(f"{folder} 按钮 {state} 渐变方向或反馈异常，实测 {first} {last}")
    if scene.name in ("outerShadow", "all"):
        red, green, _ = sample("button-normal.png", 93, 54)
        if red - green < 70:
            raise ValueError(f"{folder} 按钮下沿外阴影缺失")
        ramp = shadow_ramp(read_image(folder / "button-normal.png", scale), scale)
        if any(a <= b for a, b in zip(ramp, ramp[1:])):
            raise ValueError(f"{folder} 外阴影没有逐物理行衰减 {ramp}")
        # 原控件下边界 53，向下偏移 4，模糊半径 4。边界两侧各留一个像素用于抗锯齿。
        red, green, _ = sample("button-normal.png", 93, 58)
        if red - green < 10:
            raise ValueError(f"{folder} 按钮外阴影提前截断")
        red, green, _ = sample("button-normal.png", 93, 62)
        if red - green > 5:
            raise ValueError(f"{folder} 按钮外阴影超过指定范围")
        if scene.name == "all":
            red, green, _ = sample("button-pressed.png", 93, 54)
            if red - green > 50:
                raise ValueError(f"{folder} 按下后仍残留外阴影")
    if scene.name in ("innerShadow", "all"):
        outside = sample("entry-normal.png", 40, 18)
        first = sample("entry-normal.png", 40, 19)
        inside = sample("entry-normal.png", 40, 21)
        if outside[0] - outside[1] > 5 or any(c[0] - c[1] < 70 for c in (first, inside)):
            raise ValueError(f"{folder} 输入框内阴影应在上沿开始，实测 {outside} {first} {inside}")
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--framework", choices=REGISTRY, nargs="+")
    parser.add_argument("--scheme", choices=MODES, nargs="+", default=MODES)
    parser.add_argument("--scale", choices=(1, 2), type=int, nargs="+", default=(1, 2))
    args = parser.parse_args()
    home, root = Path.home(), args.output.absolute()
    frameworks = tuple(dict.fromkeys(args.framework or available_frameworks(core.BUNDLE)))
    check.prepare_output(home, root)
    check.compile_probes(home, frameworks)
    scenes = inputs(root)
    report = {}
    for mode, scale in product(dict.fromkeys(args.scheme), dict.fromkeys(args.scale)):
        dark = mode == "dark"
        for scene in scenes:
            folder = core.prepare_theme(core.BUNDLE, home / "preview", "teal", dark, scene.style)
            write_preview_selection(home / "preview", scene.style)
            check.settings(home, "teal", dark, folder.name, scene.contrast)
            for framework in frameworks:
                key = f"{mode}/{scale}x/{scene.name}/{framework}"
                dest = root / key
                print(key, flush=True)
                info = check.run_probe(home, framework, dest, scene, "teal", dark, scale, folder, False,
                                       scene.name not in ("plain", "all"))
                if framework == "kirigami":
                    check_kirigami(info)
                if not scene.expected(framework, folder.name, dark, fields=True).items() <= info.items():
                    raise ValueError(f"{key} 实际加载结果异常 {info}")
                baseline = "contrast-plain" if scene.contrast else "plain"
                reference = f"{mode}/{scale}x/{baseline}/{framework}"
                if reference in report and report[reference]["probe"]["geometry"] != info["geometry"]:
                    raise ValueError(f"{key} 控件尺寸改变")
                changed = verify(dest, framework, scene, scale, dark)
                report[key] = dict(probe=info, changed=changed)
                (root / "lighting.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"已核对 {len(report)} 组，目标控件变化 {sum(len(v['changed']) for v in report.values())} 帧")


if __name__ == "__main__":
    main()
