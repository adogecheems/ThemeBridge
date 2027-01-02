# SPDX-License-Identifier: GPL-3.0-or-later
"""预先固定的 KDE Connect 对照项。无对应实窗时不能从生成器推断通过。"""
from hashlib import sha256
import json
from pathlib import Path

import cairo

ROOT = Path(__file__).resolve().parents[2]
HOME = Path("/tmp/ThemeBridge")
SYSTEM = Path("/usr/lib/systemd/user-environment-generators/30-systemd-environment-d-generator")
OLD = Path("/tmp/QtAdwaita")
PERSONAL = "user-harbor-dawn"
SOURCE = Path(__file__).with_name("harbor.tbtheme")
PROFILES = ("clean", "existing", "override", "combined")
KEYS = ("QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE", "QT_PLUGIN_PATH",
        "QML_IMPORT_PATH", "QML2_IMPORT_PATH", "GTK_THEME", "GTK3_MODULES", "GIO_EXTRA_MODULES")
POINTS = {"sidebar": (25, 162), "lowerSide": (25, 483), "bar": (730, 13),
          "window": (530, 506), "card": (596, 284)}
# 固定粉色、浅色、1 倍。根据 Adwaita 区域规范独立列值，避免拿探针输出当预期。
COLORS = {"standard": (0xebebed, 0xebebed, 0xfafafb, 0xfafafb, 0xffffff),
          "soft": (0xeae4e9, 0xeae4e9, 0xf9f4f7, 0xfaf7fa, 0xfffefe),
          "enhanced": (0xe7d2de, 0xe7d2de, 0xf5e5ed, 0xf8f1f6, 0xfef9fb),
          PERSONAL: (0xe6f1f9, 0xe6f1f9, 0xe6f1f9, 0xe6f1f9, 0xf6fbff)}
EXPECTED = {name: dict(zip(POINTS, values)) for name, values in COLORS.items()}


def write(path, data):
    temp = path.with_name("." + path.name + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    temp.replace(path)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def personal_plan(styles):
    return {"personal": digest(SOURCE)} if PERSONAL in styles else {}


def saved_theme(path):
    from themebridge.packages import read_theme
    if path.is_symlink() or not path.is_file() or read_theme(path) != read_theme(SOURCE):
        raise ValueError("个人主题缺失、被替换或内容与导入前不符")
    return digest(path)


def verify_personal(folder, request, report):
    if PERSONAL not in request.get("styles", ()):
        return
    before = saved_theme(folder / "imported.tbtheme")
    after = saved_theme(folder / "restored.tbtheme")
    if (request.get("personal") != digest(SOURCE) or before != after
            or report.get("personal") != {"imported": before, "restored": after}):
        raise ValueError("个人主题的采集计划、导入文件或恢复记录不一致")


def build_id(bundle):
    files = sorted(path for path in bundle.rglob("*") if path.is_file())
    if not files:
        raise ValueError("未找到主题构建")
    data = [(str(path.relative_to(bundle)), digest(path)) for path in files]
    return sha256(json.dumps(data).encode()).hexdigest()


def color_delta(a, b):
    return max(abs((a >> i & 255) - (b >> i & 255)) for i in (0, 8, 16))


def sample(path):
    image = cairo.ImageSurface.create_from_png(str(path))
    if (image.get_width(), image.get_height()) != (945, 685):
        raise ValueError(f"实窗尺寸不符 {path.name}")
    pixels = image.get_data().cast("I")
    return {key: pixels[y * (image.get_stride() // 4) + x] & 0xffffff
            for key, (x, y) in POINTS.items()}


def identify(colors):
    return next((style for style, target in EXPECTED.items()
                 if all(k in colors and color_delta(v, colors[k]) <= 1 for k, v in target.items())), None)


def plan(profile, styles):
    if profile not in PROFILES or not styles or len(set(styles)) != len(styles) or not set(styles) <= COLORS.keys():
        raise ValueError("场景或变体无效")
    yield "before", "menu", None
    yield "before", "terminal", None
    for style in styles:
        yield style, "menu", style
        yield style, "terminal", style
        if profile in ("override", "combined"):
            yield style, "run", style
    yield "after", "menu", None
    yield "after", "terminal", None


def audit(folder):
    report = json.loads((folder / "result.json").read_text())
    request = json.loads((folder / "request.json").read_text())
    verify_personal(folder, request, report)
    if request.get("version") == 2:
        from .verify import audit_matrix
        return audit_matrix(folder, request, report)
    if (request.get("version") != 1 or not request.get("build") or report.get("request") != request
            or report.get("restored") is not True or report.get("error")):
        raise ValueError("计划不符、运行失败或恢复不完整")
    profile = request["profile"]
    expected = list(plan(profile, request["styles"]))
    entries = report["entries"]
    if (len(entries) != len(expected) or request["plan"] != [list(item) for item in expected]
            or report["before"] != report["after"] or not report.get("session")):
        raise ValueError("入口证据不完整或未恢复")
    if [step["style"] for step in report["steps"]] != request["styles"]:
        raise ValueError("缺少变体切换记录")
    for step in report["steps"]:
        style = step["style"]
        path = folder / style / "probe.log"
        if (step["configured"] is not True or step["probe"] != style or not path.is_file()
                or step["probeDigest"] != digest(path) or len(step["config"]["entries"]) != 1):
            raise ValueError(f"{style} 缺少部署或独立检查证据")
    seen = set()
    for (phase, entry, style), record in zip(expected, entries):
        if (record["phase"], record["entry"], record["requested"]) != (phase, entry, style):
            raise ValueError("入口、变体或步骤顺序不符")
        identity = tuple(record["instance"])
        if (len(identity) != 2 or not all(type(n) is int and n > 0 for n in (*identity, record["xid"]))
                or identity in seen or record["executable"] != "kdeconnect-app"
                or record["build"] != request["build"] or record["exited"] is not True):
            raise ValueError("实窗进程或构建不符")
        seen.add(identity)
        for image in ("devices", "hover"):
            path = folder / f"{phase}-{entry}" / f"{image}.png"
            if (not path.is_file() or digest(path) != record["hashes"][image]
                    or sample(path) != record[image]):
                raise ValueError(f"{phase} {entry} 缺少原始图像或取色不符")
        if style is None:
            if record["status"] != "baseline" or record["plugins"]["managed"]:
                raise ValueError("接管前或恢复后仍加载受管插件")
            continue
        if record["configured"] is not True or record["probe"] != style:
            raise ValueError("部署或独立检查未确认请求，无法建立对照")
        actual = identify(record["devices"])
        changed = color_delta(record["devices"]["card"], record["hover"]["card"]) > 1
        expected_failure = entry == "terminal" and profile in ("override", "combined")
        if expected_failure:
            if (record["status"] != "conflict" or record["plugins"]["managed"]
                    or not all(record["environment"].get(key) == "QtAdwaita"
                               for key in ("QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE"))
                    or set(record["plugins"]["old"]) != {"libqtadwaita6.so", "libqtadwaitatheme.so"}
                    or actual == style):
                raise ValueError(f"{phase} 没有复现普通入口 QtAdwaita 覆盖")
        elif (actual != style or not changed or record["status"] != ("unknown" if entry == "run" else "effective")
              or not all(record["environment"].get(key) == "ThemeBridgeQt"
                         for key in ("QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE"))
              or set(record["plugins"]["managed"]) != {"qt6", "quick", "kirigami"}):
            raise ValueError(f"{phase} {entry} 的实窗、悬停或实际插件与计划不符")
    for first, last in zip(entries[:2], entries[-2:]):
        if (first["plugins"] != last["plugins"] or first["environment"] != last["environment"]
                or first["devices"] != last["devices"] or first["hover"] != last["hover"]):
            raise ValueError("恢复后普通入口的配置或实窗与原来不同")
    return report
