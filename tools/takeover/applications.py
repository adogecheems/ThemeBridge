# SPDX-License-Identifier: GPL-3.0-or-later
"""多应用入口计划与独立取色。保留原 KDE Connect 对照的采样点。"""
from dataclasses import dataclass

import cairo

from .contract import COLORS, EXPECTED, HOME, PERSONAL, POINTS, ROOT, color_delta, plan


@dataclass(frozen=True)
class Application:
    framework: str
    desktop: str
    size: tuple[int, int]
    points: dict
    mime: str = ""
    service: str = ""


APPS = {
    "kdeconnect-app": Application("kirigami", "org.kde.kdeconnect.app", (945, 685), POINTS),
    "qbittorrent": Application("qt6", "org.qbittorrent.qBittorrent", (1240, 840),
                               dict(sidebar=(18, 375), menu=(535, 17), bar=(568, 57),
                                    browse=(540, 461), button=(12, 54)), "application/x-bittorrent"),
    "nautilus": Application("libadwaita", "org.gnome.Nautilus", (1090, 738),
                            dict(sidebar=(38, 466), browse=(450, 570), first=(450, 120),
                                 second=(450, 172), third=(450, 225)), "inode/directory", "org.gnome.Nautilus"),
}
ENTRIES = ("menu", "terminal", "file", "dbus")
# 固定 Adwaita 浅色、粉色。文件浏览区和控件反馈按规范预设，不从本轮截图学习。
BROWSE = {"standard": 0xffffff, "soft": 0xfffcfd, "enhanced": 0xfdf6f9, PERSONAL: 0xffffff}
ROWS = {"standard": (0xe4e4e4, 0xf7f7f7), "soft": (0xf8e2ec, 0xf1eeef),
        "enhanced": (0xf2cadd, 0xf8e4ee), PERSONAL: (0xe4e4e4, 0xf7f7f7)}


DIRECTORY = HOME / "城市档案"
TORRENT = HOME / "文件.torrent"


def command(app, entry, profile, root=ROOT):
    spec = APPS[app]
    doc = DIRECTORY if app == "nautilus" else TORRENT
    if entry == "file":
        return ["gio", "open", str(doc)]
    if entry == "dbus":
        return ["gdbus", "call", "--session", "--dest", spec.service,
                "--object-path", "/org/gnome/Nautilus", "--method",
                "org.freedesktop.Application.Open", str([DIRECTORY.as_uri()]), "{}"]
    if entry == "menu":
        return ["gtk-launch", spec.desktop, *([DIRECTORY.as_uri()] if app == "nautilus" else [])]
    override = ""
    if app != "nautilus" and profile in ("override", "combined"):
        override = f'. "{HOME}/override.sh"\n'
    program = [app, *([str(DIRECTORY)] if app == "nautilus" else [])]
    if entry == "run":
        program[:0] = [str(root / "bin/themebridge"), "run"]
    return ["bash", "--noprofile", "--norc", "-c", override + 'exec "$@"', "bash", *program]


def expected_css(style):
    variants = {"standard": [], "soft": ["surfaces.css", "relaxed.css", "tinted.css"],
                "enhanced": ["surfaces.css", "tinted.css"], PERSONAL: []}
    return ["gtk.css", "accent-widgets.css", "tokens.css", *variants[style]]


def compatible(app, entry):
    return (entry in ("menu", "terminal") or entry == "file" and bool(APPS[app].mime)
            or entry == "dbus" and bool(APPS[app].service))


def matrix(profile, styles, apps, entries=None):
    # v1 顺序和排障启动的适用范围不变。这里也复用其场景参数检查。
    list(plan(profile, styles))
    if not apps or not set(apps) <= APPS.keys() or len(set(apps)) != len(apps):
        raise ValueError("应用未知、重复或未指定")
    if entries is not None and (not entries or not set(entries) <= set(ENTRIES)
                                or len(set(entries)) != len(entries)):
        raise ValueError("启动入口未知、重复或未指定")
    pairs = [(app, entry) for app in apps for entry in entries or ENTRIES if compatible(app, entry)]
    if set(apps) != {a for a, _ in pairs} or entries and set(entries) != {e for _, e in pairs}:
        raise ValueError("所选入口与应用不匹配")
    if profile in ("override", "combined") and not any(
            a != "nautilus" and e == "terminal" for a, e in pairs):
        raise ValueError("QtAdwaita 负例需要 Qt 应用的普通终端入口")
    # 第一次切换时保留一个文件管理器实例。先复用，再完全退出，从相同入口重开。
    hold = next((p for p in reversed(pairs) if p[0] == "nautilus"), None)
    for phase in ("before", *styles, "after"):
        managed = phase in COLORS
        if hold and len(styles) > 1 and phase == styles[1]:
            yield [phase, *hold, "resident"]
        rows = list(pairs)
        if managed and profile in ("override", "combined"):
            rows.extend((a, "run") for a, e in pairs if e == "terminal" and a != "nautilus")
        for pair in sorted(rows, key=lambda p: p == hold and phase == styles[0]):
            keep = pair == hold and phase == styles[0] and len(styles) > 1
            yield [phase, *pair, "hold" if keep else "fresh"]


def files_ready(at):
    """固定目录有七行，每行都应绘出图标和文件名。这里只比较同一行内的差异。"""
    for row in range(7):
        y = 120 + 52 * row
        if at(265, y + 4) == at(450, y + 4):
            return False
        # 按 3 像素间隔抽样文字区域，排除只有空行、分隔线或零星噪点的画面。
        ink = sum(at(x, line) != at(450, line)
                  for line in range(y - 7, y + 8, 3) for x in range(283, 361, 3))
        if ink < 10:
            return False
    return True


def read_frame(path, app):
    spec = APPS[app]
    image = cairo.ImageSurface.create_from_png(str(path))
    if (image.get_width(), image.get_height()) != spec.size:
        raise ValueError(f"{app} 窗口尺寸不符")
    pixels = image.get_data().cast("I")
    stride = image.get_stride() // 4

    def at(x, y):
        return pixels[y * stride + x] & 0xffffff

    if app == "nautilus" and not files_ready(at):
        raise ValueError(f"{path.parent.name}/{path.name} 未显示完整七行文件")
    samples = {name: at(x, y) for name, (x, y) in spec.points.items()}
    if app == "qbittorrent":
        # 固定夹具的原生分栏为 120，旧引擎曾强制撑宽。只在两者共有的侧栏内取样。
        side = samples["sidebar"]
        anchors = ((18, 178), (18, 565), (20, 659))
        matches = sum(color_delta(side, at(x, y)) <= 1 for y in range(210, 610, 5) for x in range(14, 94, 5))
        if any(color_delta(side, at(x, y)) > 1 for x, y in anchors) or matches < 16 * 80 * .45:
            raise ValueError(f"{path.parent.name}/{path.name} 传输侧栏底色不连续或被遮挡")
    return samples


def identify_app(app, main):
    for name, colors in EXPECTED.items():
        expected = colors
        if app != "kdeconnect-app":
            expected = dict(sidebar=colors["sidebar"], browse=BROWSE[name])
            if app == "qbittorrent":
                expected.update(bar=colors["bar"], menu=colors["bar"], button=colors["bar"])
            else:
                expected.update(first=BROWSE[name], second=BROWSE[name], third=BROWSE[name])
        if all(k in main and color_delta(main[k], value) <= 1 for k, value in expected.items()):
            return name
    return None


# 与实际取色操作一一对应。只对该控件和效果给出结论。
OBSERVATIONS = {
    "nautilus": ("文件列表选区", "row.selected"),
    "qbittorrent": ("工具栏按钮", "button.hover"),
    "kdeconnect-app": ("设备卡片", "card.background"),
}


def feedback(app, main, active):
    if app == "nautilus":
        style = identify_app(app, main)
        if not style:
            return False
        selected, hover = ROWS[style]
        return all(color_delta(active[key], color) <= 1 for key, color in (
            ("first", selected), ("second", selected), ("third", hover),
            ("browse", main["browse"]), ("sidebar", main["sidebar"])))
    action = "card" if app == "kdeconnect-app" else "button"
    return color_delta(main[action], active[action]) > 1 and all(
        color_delta(main[key], active[key]) <= 1 for key in main if key != action)
