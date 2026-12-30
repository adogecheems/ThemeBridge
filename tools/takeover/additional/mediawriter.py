# SPDX-License-Identifier: GPL-3.0-or-later
"""核对 Fedora Media Writer 5.3.2 的首屏，仅读取隔离副本和两帧单选操作。"""
import os
from pathlib import Path
import shutil

from .images import Region, near, require
from .routes import DESKTOP
from ..contract import digest


# 仅用于固定版本的普通入口验收。签名与来源见采集说明，项目不提供应用二进制。
APP = "mediawriter"
FILES = {APP: Path("bin") / APP, DESKTOP[APP]: Path("share/applications") / DESKTOP[APP]}
HASHES = {APP: "5c0fdb6c805db5c24932283bcdabea298b6775fb03c18b3df3e8cd87a23f8d70",
          DESKTOP[APP]: "f40b0d00dd96229af68caea94ce7cb291b03efa59461f6958709f6348c10b917"}
PREFIX = Path("/usr/local")
BOUNDS = (0, 0, 880, 560)


def programs(root):
    # 外层读取用户明确指定的本地目录，采集进程只读沙箱临时挂载点。
    prefix = PREFIX if root is None else Path(root).resolve() / "usr"
    files = {name: prefix / part for name, part in FILES.items()}
    for name, path in files.items():
        require(path.resolve() == path and path.is_file() and digest(path) == HASHES[name],
                f"{name} 与固定版本不符或是符号链接")
    require(os.access(files[APP], os.X_OK), "程序不可执行")
    return files


def mounts_for(root):
    # 不暴露副本中的其他可执行文件、库或启动脚本。离开挂载命名空间后自动失效。
    args = ["--tmpfs", PREFIX]
    for name, path in programs(root).items():
        args.extend(("--ro-bind", path, PREFIX / FILES[name]))
    return [*args, "--remount-ro", PREFIX]


def check_isolation():
    require(os.getenv("DBUS_SYSTEM_BUS_ADDRESS") == "disabled:" and not Path("/run/udisks2").exists()
            and not any(p.is_block_device() for p in Path("/dev").rglob("*")),
            "第三方 Quick 测试不可访问系统总线或块设备")
    require(shutil.which(APP) == str(programs(None)[APP]), "普通入口没有找到受测程序")


def option(image):
    # 原始控件和受管控件的文字基线不同，按第二行标签定位。禁止点击操作页脚。
    lines = [y for y in range(338, 385) if image.ink(145, y, 200, y+1)]
    require(lines and 7 <= lines[-1] - lines[0] <= 19, "未找到第二项文件来源")
    return [161, (lines[0] + lines[-1]) // 2]


def option_point(path):
    return option(Region(path, BOUNDS))


def surfaces(image, palette):
    require((image.w, image.h) == BOUNDS[2:] and 1900 <= image.ink(317, 45, 570, 240) <= 3600
            and 240 <= image.ink(334, 258, 545, 294) <= 650
            and 45 <= image.ink(145, 300, 248, 334) <= 160
            and 20 <= image.ink(145, 339, 200, 383) <= 100
            and image.ink(47, 485, 112, 530) >= 17 and image.ink(782, 485, 830, 530) >= 15,
            "缺少来源图案、标题、选项或页脚按钮")
    option(image)
    window = image.color(30, 410, 780, 459)
    require(near(window, image.color(610, 56, 826, 383)), "窗口表面不完整")
    # 控件处于不同的垂直位置。取两种高度共有的按钮内部，避开文字和边线。
    about, next_button = image.at(45, 509), image.at(782, 509)
    style = next((name for name, spec in palette.items() if near(window, spec["window"])
                  and near(about, spec["field"]) and near(next_button, spec["field"])), None)
    return dict(measured=dict(window=window, about=about, next=next_button), style=style)


def selection(first, second, point, style):
    """检查选区确实从自动下载切换到本地文件，不能靠悬停或整窗抖动通过。"""
    require(point == option(first) == option(second), "来源选项点击位置不符")
    if style is None:
        require(near(first.at(38, 414), 0xefefef), "未能核实初始或恢复的窗口颜色")
    fill, minimum = (0xd56199, 160) if style else (0x4b4b4b, 10)
    changed = 0
    for index, (top, bottom) in enumerate(((303, 337), (338, 380))):
        box = (100, top, 136, bottom)
        a, b = (list(r.area(*box, 1)) for r in (first, second))
        selected, clear = (b, a) if index else (a, b)
        require(selected.count(fill) >= minimum and not clear.count(fill), "两项来源未按预期交换选中标记")
        changed += sum(x != y for x, y in zip(a, b))
    total = sum(a != b for a, b in zip(first.pixels, second.pixels))
    require(total - changed <= 25, "单选项之外出现了意外画面变化")
    return changed
