# SPDX-License-Identifier: GPL-3.0-or-later
"""按实际显示的客户区测量。取色避开字形，边距、焦点和行高按物理像素换算。"""
from collections import Counter
from itertools import groupby
import json

from themebridge import core
from themebridge.engines import GTK3_MODULE, REGISTRY
from . import files
from .compare import read_image
from .consistency import delta
from .layer_layout import mix


class Frame:
    def __init__(self, path, scale, size):
        self.image = read_image(path, scale, size)
        self.scale = scale
        self.stride = self.image.get_stride() // 4
        self.pixels = self.image.get_data().cast("I")

    def at(self, x, y):
        return self.pixels[round(y * self.scale) * self.stride + round(x * self.scale)] & 0xffffff

    def extent(self, start, stop, test):
        points = [i for i in range(start * self.scale, stop * self.scale) if test(i / self.scale)]
        if not points:
            raise ValueError(f"在 {start} 至 {stop} 间找不到预期边界")
        return [points[0] / self.scale, (points[-1] + 1) / self.scale]

    def row(self, x, y):
        """从纯色采样点向两端展开，不跨越边框或分隔线。"""
        fill = self.at(x, y)
        start, end = y * self.scale, y * self.scale
        while start > 0 and self.at(x, (start - 1) / self.scale) == fill:
            start -= 1
        while end < self.image.get_height() and self.at(x, end / self.scale) == fill:
            end += 1
        return start / self.scale, end / self.scale

    def ink(self, x, end, y, background):
        return self.extent(x, end, lambda u: any(delta(self.at(u, v), background) > 32
                                                 for v in range(y - 8, y + 8)))


def focus_outline(before, keyboard, region):
    """计算两条截线上的四边及线宽。只有文字获得焦点时，上边界与完整选区不符。"""
    left, right, top, bottom = region
    x, y = left + 17, (top + bottom) / 2

    def outline(start, stop, different):
        start, stop = round(start * before.scale), round(stop * before.scale)
        runs = []
        for changed, points in groupby(range(start, stop), lambda p: different(p / before.scale)):
            if changed:
                line = list(points)
                runs.append([line[0] / before.scale, (line[-1] + 1) / before.scale])
        return runs

    def changed(u, v):
        return delta(before.at(u, v), keyboard.at(u, v)) > 12

    return [outline(left - 3, right + 3, lambda u: changed(u, y)),
            outline(top - 3, bottom + 3, lambda v: changed(x, v))]


def focus_errors(bounds, outline):
    errors = []
    for direction, target, lines in zip(("横向", "纵向"), (bounds[:2], bounds[2:]), outline):
        if len(lines) != 2 or [lines[0][0], lines[1][1]] != list(target):
            errors.append(f"焦点框{direction}边界 {lines} 未包住完整选区 {target}")
        elif any(end - start != 2 for start, end in lines):
            errors.append(f"焦点框{direction}线宽应为 2，实测 {lines}")
    return errors


def button(frame):
    """从右下角反向定位末按钮，避免预设窗口边距掩盖图文被裁切。"""
    background = frame.at(887, 681)
    _, bottom = frame.extent(614, 682, lambda y: frame.at(826, y) != background)
    _, top = frame.extent(590, int(bottom), lambda y: frame.at(826, y) == background)
    mid = round((top + bottom) / 2)
    _, end = frame.extent(800, 885, lambda x: frame.at(x, mid) != background)
    _, start = frame.extent(720, int(end), lambda x: frame.at(x, mid) == background)
    fill = frame.at(start + 9, mid)
    left, right = frame.ink(round(start + 4), int(end - 1), mid, fill)
    return dict(height=bottom - top, margins=[890 - end, 685 - bottom], padding=[left - start, end - right])


def settings_selection(at):
    """同时核对两项，排除尚未更新的旧帧和两行同时着色的过渡帧。"""
    return tuple(at(47, y) != at(47, 354) for y in (46, 134))


def transfer_side(at):
    """从导航首行和分类首行同色的连续选区中取靠左留白，避开图标、文字和滚动条。"""
    for x in range(10, 100):
        selected = at(x, 140)
        if selected != at(x, 375) and all(at(i, 140) == at(i, 730) == selected for i in range(x, x + 12)):
            return x + 9
    raise ValueError("没有找到导航与分类的共同选区")


def transfer_targets(at):
    """详情尚未展开时，从连续的图文组中找普通和内容两个页签，排除最右边的速度按钮。"""
    background = at(1002, 789)
    groups = []
    for x in range(115, 900):
        if all(at(x, y) == background for y in range(786, 794)):
            continue
        if not groups or x - groups[-1][1] > 20:
            groups.append([x, x])
        groups[-1][1] = x
    if len(groups) != 5:
        raise ValueError(f"任务详情的五个页签边界不完整，实测 {groups}")
    return tuple((left + right) // 2 for left, right in (groups[0], groups[-1]))


def transfer_tabs(at, targets):
    """核对两个页签下沿及空白处。移入新页签时，原选区也必须退回。"""
    # 详情展开后应在任务列表下方看到分栏分隔线或正文。
    if all(at(400, y) == at(400, 440) for y in range(276, 640)):
        return False, False
    return tuple(at(x, 800) != at(1002, 800) for x in targets)


def transfer_category(at, side):
    selected = at(side, 140)
    return tuple(at(side, y) == selected for y in (730, 800))


def transfer_actions(content, details, category, targets, side):
    """用选区互换验证详情页和分类，排除鼠标经过或只改了焦点的情况。"""
    return dict(details=transfer_tabs(content.at, targets) == (False, True)
                and transfer_tabs(details.at, targets) == (True, False),
                category=transfer_category(details.at, side) == (True, False)
                and transfer_category(category.at, side) == (False, True))


TRANSFER_XS = range(500, 800)
TRANSFER_YS = (170, 199, 225, 251)


def transfer_samples(at):
    """取四行相同区间的底色。单个字形或进度文字会随悬停变色，不能代表整行。"""
    return [Counter(at(x, y) for x in TRANSFER_XS).most_common(1)[0] for y in TRANSFER_YS]


def transfer_fills(samples):
    if any(count * 2 <= len(TRANSFER_XS) for _, count in samples):
        return None
    return [color for color, _ in samples]


def qbittorrent(shot):
    main, rows, content, details, category = [shot(name, (1240, 840))
                                             for name in ("list", "rows", "content", "details", "category")]
    narrow = shot("narrow", (825, 590))
    second, keyboard, pointer, settled, tab = [shot(name, (890, 685))
                                               for name in ("download", "keyboard", "pointer", "settled", "tab")]
    side = transfer_side(main.at)
    base = transfer_fills(transfer_samples(main.at))
    fourth = transfer_fills(transfer_samples(shot("fourth", (1240, 840)).at))
    fills = transfer_fills(transfer_samples(rows.at))
    if base is None or fourth is None or fills is None:
        raise ValueError("任务行缺少过半一致的底色")
    if (base[:2] != base[2:] or fourth[2] != base[2] or fills[3] != base[3]
            or fills[0] != fills[1] or fills[0] in base or fills[0] == fills[2]
            or fourth[3] != fills[2] or fills[2] in base or fourth[:2] != fills[:2]):
        raise ValueError("任务行隔行悬停、选区或移出恢复不匹配")
    selected = tab.at(47, 46)
    bounds = [*tab.extent(10, 170, lambda x: tab.at(x, 54) == selected), *tab.row(47, 46)]
    left, _ = tab.extent(0, 95, lambda x: tab.at(x, 350) == tab.at(47, 350))
    colors = dict(menu=main.at(535, 17), bar=main.at(568, 57), status=main.at(53, 828),
                  narrowStatus=narrow.at(53, 578), tabs=content.at(1002, 788),
                  sidebar=main.at(side, 375), narrowSide=narrow.at(side, 367), settingsSide=tab.at(47, 354),
                  browse=main.at(540, 461), content=content.at(708, 541), card=details.at(800, 434),
                  selected=fills[0], next=fills[1], hover=fills[2])
    first = main.at(side, 140)
    start, end = main.row(side, 140)
    row_left, _ = main.extent(0, 184, lambda x: main.at(x, 140) == first)
    pane, _ = main.extent(0, 150, lambda x: main.at(x, 375) == colors["sidebar"])
    return dict(colors=colors, navigation=dict(height=end - start, inset=row_left - pane),
                settings=dict(bounds=bounds, fillInset=bounds[0] - left, button=button(tab),
                              focus=focus_outline(tab, keyboard, bounds),
                              pointer=focus_outline(tab, pointer, bounds),
                              settled=focus_outline(tab, settled, bounds)),
                moved=(settings_selection(second.at) == (False, True)
                       and settings_selection(keyboard.at) == (True, False)),
                **transfer_actions(content, details, category, transfer_targets(main.at), side))


def paper_colors(drawing):
    # 居中纸张的左边随初次缩放变化，2× 时 x=378 会落在红色页框上。
    # 在横线以上的页眉留白固定取三点。任一处被主题染色都必须单独报错。
    return dict(paperLeft=drawing.at(555, 155), paper=drawing.at(675, 152),
                paperRight=drawing.at(818, 155))


def chooser(shot, app):
    initial, selected = [shot(name, (940, 620)) for name in ("chooser", "selected")]
    colors = dict(sidebar=initial.at(45, 336), path=initial.at(560, 22), header=initial.at(465, 65),
                  browse=initial.at(520, 421), filter=initial.at(25, 538), actions=initial.at(25, 599),
                  selected=selected.at(530, 133), hover=selected.at(530, 169))
    fill = selected.at(112, 62)
    top, bottom = selected.row(112, 62)
    left, right = selected.extent(0, 155, lambda x: selected.at(x, 62) == fill)
    _, edge = selected.extent(0, 155, lambda x: selected.at(x, 337) == selected.at(45, 337))
    mid = round((top + bottom) / 2)
    icon, _ = selected.ink(11, 33, mid, fill)
    label, _ = selected.ink(39, 89, mid, fill)
    _, x = initial.extent(820, 940, lambda x: initial.at(x, 593) != colors["actions"])
    _, y = initial.extent(570, 620, lambda y: initial.at(865, y) != colors["actions"])
    # 系统高对比度的 GTK 3 文件视图使用较短的行。
    if colors["selected"] == colors["browse"]:
        colors["selected"] = selected.at(530, 114)
        inside = selected.row(530, 114)
    else:
        inside = selected.row(530, 133)
    # 统计左侧实际留白。导航栏右边有一条 1px 分隔线。
    data = dict(colors=colors, geometry=dict(sideWidth=edge, sideInset=left, sideRight=edge - right, sideTop=top,
                sideHeight=bottom - top, iconInset=icon - left, labelInset=label - left,
                rowInside=list(inside), rightGap=940 - x, bottomGap=620 - y))
    if app == "xournalpp":
        drawing, narrow = shot("workspace", (1240, 840)), shot("narrow", (830, 655))
        colors.update(menu=drawing.at(700, 13), tools=drawing.at(927, 50), bottom=drawing.at(635, 801),
                      thumbnails=drawing.at(59, 554), narrowMenu=narrow.at(699, 13),
                      **paper_colors(drawing))
    return data


def kdeconnect(shot):
    device, hover, down, tab = [shot(name, (945, 685)) for name in ("devices", "hover", "pressed", "tab")]
    settings = shot("settings", (900, 540))
    narrow, small = shot("narrow", (495, 664)), shot("device-narrow", (430, 664))
    top, bottom = device.row(596, 279)
    middle = round((top + bottom) / 2)
    card = device.at(596, middle)
    left, right = device.extent(313, 933, lambda x: device.at(x, middle) == card)
    text, _ = device.ink(round(left + 4), round(left + 60), middle, card)
    row2 = round(bottom + (bottom - top) / 2)
    return dict(colors=dict(sidebar=device.at(25, 162), lowerSide=device.at(25, 483),
                            sideHeader=device.at(156, 15), bar=device.at(730, 13), card=card,
                            window=device.at(530, 506), settingsBar=settings.at(701, 18),
                            settingsCard=settings.at(570, 109), narrowBar=narrow.at(365, 18),
                            narrowCard=narrow.at(386, 109), deviceBar=small.at(167, 18),
                            hover=hover.at(596, middle), pressed=down.at(596, middle)),
                geometry=dict(height=bottom - top, padding=text - left, left=left, right=right),
                tab=any(delta(device.at(x, row2), tab.at(x, row2)) > 4
                        for x in range(round(left) - 2, round(left) + 6)))


def vlc(shot):
    initial = shot("list", (960, 630))
    rows, narrow = shot("rows", (960, 630)), shot("narrow", (600, 390))
    # 窄窗右端是菜单溢出图标，在末项文字与图标间的空白取色。
    return dict(colors=dict(bar=initial.at(725, 14), narrowBar=narrow.at(535, 14),
                            browse=initial.at(624, 503), sidebar=initial.at(122, 359),
                            selected=rows.at(624, 157), next=rows.at(624, 185),
                            last=rows.at(624, 213), hover=rows.at(624, 269)))


def curve(shot):
    editor, duration, tab = [shot(name, (1500, 800)) for name in ("editor", "duration", "tab")]
    top, bottom = duration.row(1310, 47)
    # 取代码区左侧留白，避开会随字号和变体换行的数字。
    return dict(colors=dict(window=editor.at(42, 24), canvas=editor.at(123, 98), code=editor.at(1166, 137)),
                fieldHeight=bottom - top + 4,
                tab=any(duration.at(x, 48) != tab.at(x, 48) for x in range(1140, 1170)))


def verify_plugins(app, plugins):
    """离线复核也要求对应的可执行模块，普通 Quick 不能代替 Kirigami。"""
    def modules(*keys):
        return {path for key in keys for path in REGISTRY[key].files if path.endswith(".so")}

    allowed = {"qbittorrent": [modules("qt6")], "qmleasing-qt5": [modules("qt5")],
               "vlc": [modules("qt5"), modules("qt6")], "kdeconnect-app": [modules("qt6", "kirigami")],
               "xournalpp": [{GTK3_MODULE}], "loupe": [{"libadwaita-1.so"}]}
    if (not isinstance(plugins, list) or not all(isinstance(p, str) for p in plugins)
            or set(plugins) not in allowed[app] or len(plugins) != len(set(plugins))):
        raise ValueError(f"{app} 实际加载记录缺失或模块不符，实测 {plugins}")


def measure(path, scale):
    def shot(name, size):
        return Frame(path / f"{name}.png", scale, size)

    app = path.name
    plugins = json.loads((path / "plugins.json").read_text())
    verify_plugins(app, plugins)
    if app in ("loupe", "xournalpp"):
        data = chooser(shot, app)
    else:
        data = {"qbittorrent": qbittorrent, "kdeconnect-app": kdeconnect,
                "vlc": vlc, "qmleasing-qt5": curve}[app](shot)
    return dict(plugins=plugins, **data)


def check(reference, apps, style, accent, dark, contrast):
    info = reference[style]
    errors = list(info["errors"])
    native = reference.get("native", {}).get("nautilus")
    if not native or "nautilus" not in info:
        return errors + ["缺少 Nautilus 实窗参照"]
    if style == "native":
        return errors
    if "standard" not in reference:
        return errors + ["缺少已应用的标准变体参照"]
    base = reference["standard"]
    accent = int(core.ACCENTS[accent]["fill"][1:], 16)
    mode = "standard" if contrast else style
    view = info["nautilus"]
    errors.extend(f"Nautilus {e}" for e in files.check(native, view, mode, accent, dark))
    # 对照不从引擎读取尺寸或混色比例。避免共享参数同时出错时互相误判为一致。
    window, bar, card = {"standard": (0, 0, 0), "soft": (2, 4, 1), "enhanced": (6, 14, 5 if dark else 4)}[mode]
    bg = 0x222226 if dark else 0xfafafb
    roles = dict(view, window=mix(bg, accent, window), bar=mix(bg, accent, bar),
                 card=mix(0x333337 if dark else 0xffffff, accent, card),
                 code=native["browse"], paper=0xffffff, paperLeft=0xffffff, paperRight=0xffffff, canvas=0xffffff)
    roles.update(filter=mix(0x2e2e32 if dark else 0xffffff, accent, bar))
    for role, names in (("bar", ("menu", "tabs", "status", "narrowStatus", "tools", "bottom", "narrowMenu",
                                 "narrowBar", "settingsBar", "deviceBar")),
                        ("card", ("narrowCard", "settingsCard")),
                        ("sidebar", ("lowerSide", "sideHeader", "settingsSide", "thumbnails", "narrowSide")),
                        ("window", ("actions",)), ("browse", ("path", "header", "content"))):
        for name in names:
            roles[name] = roles[role]
    for app in apps:
        if app not in info or app not in base:
            errors.append(f"{app} 缺少实窗或标准参照")
            continue
        result = info[app]
        standard = base[app]
        colors = result["colors"]

        def require(condition, reason):
            if not condition:
                errors.append(f"{app} {reason}")

        for key, color in colors.items():
            if contrast:
                expected = standard["colors"][key]
            elif key in ("pressed", "hover") and app == "kdeconnect-app":
                continue
            elif key in ("selected", "next", "last", "hover") and app in ("qbittorrent", "vlc"):
                # 默认任务表使用系统强调色，文件浏览器的标准选区自设中性强调色。
                expected = roles["hover" if key == "hover" else "selected"]
                if mode == "standard" and key != "hover":
                    expected = mix(view["browse"], accent, 25)
            else:
                expected = roles[key]
            require(delta(color, expected) <= 1, f"{key} 实测 #{color:06x}，预期 #{expected:06x}")

        if app in ("qbittorrent", "vlc"):
            require(len({colors[k] for k in ("selected", "hover", "browse")}) == 3,
                    "多选、悬停与空白区没有分别呈现")
        if app == "qbittorrent":
            nav, settings = result["navigation"], result["settings"]
            button_data = settings["button"]
            require(nav == {"height": 36, "inset": 6}, f"导航选区 {nav}，预期高度 36、外距 6")
            require(result["details"], "未从内容切回普通详情页")
            require(result["category"], "分类没有从全部切到资料")
            require(result["moved"], "设置页未切换")
            require(settings["bounds"][0] == settings["bounds"][2] == 30,
                    f"设置选区应距窗口左上各 24 + 6，实测 {settings['bounds']}")
            require(button_data["margins"] == [24, 24], f"按钮外距 {button_data['margins']}，预期右下各 24")
            require(button_data["height"] == (40 if mode == "soft" else 34), f"按钮高度异常 {button_data}")
            left, right = button_data["padding"]
            require(min(left, right) >= 15 and abs(left - right) <= 3, f"按钮图文未居中 {button_data}")
            for problem in focus_errors(settings["bounds"], settings["focus"]):
                require(False, problem)
            require(not any(settings["settled"]), "切回鼠标 3 秒后仍有键盘焦点框")
            if mode == "enhanced":
                require(settings["bounds"] == standard["settings"]["bounds"], "染色改变了导航选区尺寸")
        elif app == "kdeconnect-app":
            require(result["tab"], "表单键盘焦点未移动到第二行")
            require(len({colors[k] for k in ("card", "hover", "pressed")}) == 3, "卡片悬停或按住未生效")
            geo = result["geometry"]
            require(geo["height"] == (60 if mode == "soft" else 54), f"表单行高度异常 {geo}")
            # 字形 F 左侧带有一个逻辑像素的字面留白。
            require(abs(geo["padding"] - 15) <= 1, f"卡片文字起点异常 {geo}")
        elif app == "qmleasing-qt5":
            require(result["tab"], "时长框按 Tab 后焦点未移动")
            require(result["fieldHeight"] == (40 if mode == "soft" else 34), "时长框高度与变体不符")
        elif app in ("loupe", "xournalpp"):
            geo = result["geometry"]
            if contrast:
                require(geo == standard["geometry"], "系统高对比度下几何与标准变体不同")
                continue
            require(len({colors[k] for k in ("selected", "hover", "browse")}) == 3, "文件选区或悬停未生效")
            if "loupe" not in info:
                errors.append("缺少 libadwaita 文件选择器")
                continue
            target = info["loupe"]["geometry"]
            for key in ("sideWidth", "sideInset", "sideRight", "sideTop", "sideHeight", "rightGap", "bottomGap", "rowInside"):
                require(geo[key] == target[key], f"文件选择器 {key} 实测 {geo[key]}，Loupe 为 {target[key]}")
            for key in ("iconInset", "labelInset"):
                require(abs(geo[key] - target[key]) <= 1, f"{key} 实测 {geo[key]}，Loupe 为 {target[key]}")
    return errors
