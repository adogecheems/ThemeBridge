# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离会话中用真实键鼠事件操作应用，不调用预览或替换其控件。"""
from contextlib import contextmanager, nullcontext
import ctypes as c
from hashlib import sha1
import json
from itertools import groupby
import os
from pathlib import Path
import shlex
import struct
import subprocess
import sys
import time
import traceback
import wave

from themebridge import core, qt_login
from themebridge.engines import GTK3_MODULE, REGISTRY
from .applications import GENERATOR, HOME
from .app_checks import (TRANSFER_XS, TRANSFER_YS, settings_selection, transfer_category,
                         transfer_fills, transfer_samples, transfer_side, transfer_tabs, transfer_targets)
from .cases import Case
from .check import deployment, settings, FONT
from .files import key, sample_folder, take
from .reading import verify_qt_plugins
from .x11 import Window, connect


def xsettings(connection, theme, scale):
    # Xvfb 没有 GNOME 设置守护进程。像桌面一样发布已部署的主题名，避免 GTK_THEME 强制加载。
    x, display, _ = connection
    x.XDefaultRootWindow.restype = c.c_ulong
    root = x.XDefaultRootWindow(display)
    owner = x.XCreateSimpleWindow(display, root, -4, -4, 1, 1, 0, 0, 0)
    selection = x.XInternAtom(display, b"_XSETTINGS_S0", False)
    if x.XGetSelectionOwner(display, selection):
        raise RuntimeError("显示中已有 XSettings 管理器")
    x.XSetSelectionOwner(display, selection, owner, 0)
    atom = x.XInternAtom(display, b"_XSETTINGS_SETTINGS", False)
    values = {"Net/ThemeName": theme, "Gtk/FontName": FONT, "Gtk/EnableAnimations": 0,
              "Gtk/CursorBlink": 0, "Gdk/WindowScalingFactor": scale, "Gdk/UnscaledDPI": 96 * 1024}

    def padded(value):
        return value + bytes(-len(value) % 4)

    raw = struct.pack("<B3xII", 0, 1, len(values))
    for name, value in values.items():
        raw += struct.pack("<BxH", isinstance(value, str), len(name)) + padded(name.encode()) + struct.pack("<I", 1)
        if isinstance(value, str):
            raw += struct.pack("<I", len(value.encode())) + padded(value.encode())
        else:
            raw += struct.pack("<i", value)
    x.XChangeProperty(display, owner, atom, atom, 8, 0, raw, len(raw))
    x.XSync(display, False)
    if x.XGetSelectionOwner(display, selection) != owner:
        raise RuntimeError("无法发布本次 GTK 设置")


def login():
    output = subprocess.check_output([GENERATOR], text=True, timeout=10)
    for line in output.splitlines():
        if line.startswith(("QT_", "QML_", "GTK3_MODULES=")):
            name, value = shlex.split(line)[0].split("=", 1)
            os.environ[name] = value
    if qt_login.session_check(core.BUNDLE, os.environ).has_problem:
        raise RuntimeError("隔离登录环境未继承样式或插件路径")
    if not os.environ.get("QT_STYLE_OVERRIDE") or not os.environ.get("QT_QUICK_CONTROLS_STYLE"):
        raise RuntimeError("未指定登录样式")


class Application(Window):
    def windows(self):
        # 选择器关闭时窗口随时可能销毁。只在本次独立 Xvfb 上同步读取顶层和属性，
        # 释放服务器后才返回快照，等待、取图和事件分发都在保护范围之外。
        children, count = c.POINTER(c.c_ulong)(), c.c_uint()
        root, parent = c.c_ulong(), c.c_ulong()
        result = {}
        self.x.XGrabServer(self.display)
        try:
            if not self.x.XQueryTree(self.display, self.root, c.byref(root), c.byref(parent),
                                     c.byref(children), c.byref(count)):
                raise RuntimeError("无法枚举测试显示内的窗口")
            for xid in children[:count.value]:
                a = self.attributes(xid)
                if (a.map_state == 2 and min(a.width, a.height) > 100 * self.scale
                        and self.property(xid, b"_NET_WM_PID") == [self.process.pid]):
                    result[xid] = (a.width, a.height)
        finally:
            self.x.XUngrabServer(self.display)
            self.x.XSync(self.display, False)
            if children:
                self.x.XFree(children)
        return result

    def find(self):
        return next(iter(self.windows()), None)

    def show(self, width, height, *, dialog=False):
        if dialog:
            self.xid = self.wait(lambda: next((w for w in self.windows() if w != self.xid), None))
        self.size = (width, height)
        self.x.XMoveResizeWindow(self.display, self.xid, 0, 0, width * self.scale, height * self.scale)
        self.x.XRaiseWindow(self.display, self.xid)
        self.x.XSetInputFocus(self.display, self.xid, 1, 0)
        self.move(2, 2)
        time.sleep(.25)

    def return_from_dialog(self, parent):
        # Xvfb 没有窗口管理器，销毁对话框后焦点可能停在根窗口。
        # 先确认原进程确实只剩主窗，再由测试端执行通常的回焦。
        def dialog_closed():
            return parent if list(self.windows()) == [parent] else None

        self.xid = self.wait(dialog_closed)
        self.x.XSetInputFocus(self.display, self.xid, 1, 0)
        current, revert = c.c_ulong(), c.c_int()
        self.x.XGetInputFocus(self.display, c.byref(current), c.byref(revert))
        if current.value != parent:
            raise RuntimeError("关闭文件选择器后主窗没有取得退出按键的焦点")

    def shot(self, name, *, ready=None):
        # 加载文件列表或恢复窗口状态后，应用可能延迟回写初始尺寸。
        for _ in range(3):
            attrs = self.attributes(self.xid)
            if (attrs.width, attrs.height) == tuple(v * self.scale for v in self.size):
                break
            self.show(*self.size)
        return self.capture(self.dest / f"{name}.png", self.size, ready=ready)

    def hold(self, x, y, release):
        self.move(x, y)
        self.shot("hover")
        self.button(True)
        try:
            self.shot("pressed")
            self.move(*release)
        finally:
            self.button(False)
        self.move(2, 2)


@contextmanager
def launch(connection, dest, scale, command, *plugins):
    dest.mkdir()
    with (dest / "application.log").open("w") as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
    try:
        win = Application(connection, process, scale)
        win.dest = dest
        time.sleep(.5)
        mappings = Path(f"/proc/{process.pid}/maps").read_text()
        required = []
        for plugin in plugins:
            if plugin == "widgets":
                # 发行版可用 Qt 5 或 Qt 6 构建 VLC。按实际控件库要求对应样式。
                plugin, = [f"qt{version}" for version in (5, 6) if f"/libQt{version}Widgets.so" in mappings]
            if plugin == "libadwaita":
                if "/libadwaita-1.so" not in mappings:
                    raise RuntimeError("未加载 libadwaita")
                required.append("libadwaita-1.so")
            elif plugin == "gtk3":
                path = str(core.BUNDLE / GTK3_MODULE)
                if not any(row.endswith(" " + path) and "x" in row.split()[1] for row in mappings.splitlines()):
                    raise RuntimeError("GTK 3 事件模块未加载")
                required.append(GTK3_MODULE)
            else:
                target = REGISTRY[plugin]
                verify_qt_plugins(target, mappings)
                required.extend(path for path in target.files if path.endswith(".so"))
        (dest / "plugins.json").write_text(json.dumps(required, indent=2))
        yield win
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=7)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise


def tasks(home):
    # 九条互不相同的本地私有任务，无 Tracker，启动时停止，另由网络命名空间隔离。
    result = []
    for n, label in enumerate(("城市地图", "步道设计", "植被调查", "规划说明", "地形剖面", "气象记录",
                               "建筑档案", "航拍底图", "年度报告"), 1):
        name = f"{n:02} {label}.pdf".encode()
        piece = sha1(bytes([n]) * 32768).digest()
        file = home / f"{n}.torrent"
        file.write_bytes(b"d4:infod6:lengthi32768e4:name%d:%s12:piece lengthi32768e6:pieces20:" %
                         (len(name), name) + piece + b"7:privatei1eee")
        result.append(file)
    return result


def transfer_pointer(win):
    root, child, mask = c.c_ulong(), c.c_ulong(), c.c_uint()
    rx, ry, x, y = (c.c_int() for _ in range(4))
    if not win.x.XQueryPointer(win.display, win.root, c.byref(root), c.byref(child), c.byref(rx), c.byref(ry),
                               c.byref(x), c.byref(y), c.byref(mask)):
        raise RuntimeError("无法读取任务列表指针")
    return [child.value, rx.value, ry.value]


def transfer_loaded(at):
    # 本地样例共有九个停止的任务。启动时会短暂显示较长的校验状态，期间名称也会换色。
    # 逐行检查名称、状态文字与状态右侧留白，等列表加载完再操作和记录选区。
    for y in range(144, 369, 28):
        background = at(540, y)
        if (all(at(x, y) == background for x in range(165, 225))
                or all(at(x, y) == background for x in range(445, 490))
                or any(at(x, y) != background for x in range(500, 540))):
            return False
    return True


def transfer_rows(win, initial):
    # 第四行和第三行都必须出现悬停，指针移走后第四行还需恢复原有底色。
    data = initial.get_data()

    def at_start(x, y):
        offset = (y * initial.get_stride() + x * 4) * win.scale
        return bytes(data[offset:offset + 3])

    def measure(at, record):
        samples = transfer_samples(at)
        record.update(colors=[v[::-1].hex() for v, _ in samples], counts=[count for _, count in samples])
        return transfer_fills(samples)

    initial_record = {}
    base = measure(at_start, initial_record)
    trace = dict(xs=[TRANSFER_XS.start, TRANSFER_XS.stop], ys=TRANSFER_YS, scale=win.scale,
                 initial=initial_record["colors"], initialCounts=initial_record["counts"])
    if base is None or base[:2] != base[2:]:
        (win.dest / "hover.json").write_text(json.dumps(trace, indent=2))
        raise RuntimeError("初始任务行底色不稳定或隔行不匹配")
    selected_text = None

    def sample(name, y, previous=None):
        target = [win.xid, 470 * win.scale, y * win.scale]
        record = trace[name] = dict(target=target, frames=0, complete=False)
        win.move(470, y)

        def ready(at):
            nonlocal current, selected_text
            current = measure(at, record)
            record["frames"] += 1
            record["actual"] = transfer_pointer(win)
            if current is None or record["actual"] != target:
                return False
            # 两次悬停之间选中行的任务名称必须保持原位，防止滚到另一组同底色的任务。
            text = tuple(at(x, row) for row in TRANSFER_YS[:2] for x in range(160, 225))
            if previous is None:
                first, second, third, fourth = current
                selected_text = text
                return (first == second and first not in base[:2] and third == base[2]
                        and fourth != first and fourth not in base[2:])
            record["sameSelection"] = text == selected_text
            return record["sameSelection"] and current == [*previous[:2], previous[3], base[3]]

        current = None
        try:
            win.shot(name, ready=ready)
            record["complete"] = True
            return current
        except RuntimeError:
            # 最后一次取样值留在日志。另存超时后的实窗，不用迟到的帧补交。
            try:
                win.shot(name + "-failed")
            except RuntimeError as error:
                record["diagnosticError"] = str(error)
            raise
        finally:
            (win.dest / "hover.json").write_text(json.dumps(trace, indent=2, ensure_ascii=False))

    fourth = sample("fourth", 251)
    sample("rows", 216, fourth)


def qbittorrent(conn, dest, scale):
    home = Path.home()
    cmd = ["qbittorrent", "--no-splash", "--confirm-legal-notice", "--skip-dialog=true", "--add-stopped=true",
           "--category=资料", f"--save-path={home / '演示'}", *tasks(home)]
    with launch(conn, dest, scale, cmd, "qt6") as win:
        win.show(1240, 840)
        win.click(262, 111)
        initial = win.shot("list", ready=transfer_loaded)
        win.click(278, 162)
        key(win, "Shift_L", "Down")
        transfer_rows(win, initial)
        win.click(278, 162)
        def select_tab(x):
            if scale == 2:
                win.show(1240, 512)
            win.click(x, win.size[1] - 48)
            if scale == 2:
                win.show(1240, 840)
        pixels = initial.get_data().cast("I")
        stride = initial.get_stride() // 4
        def pixel(x, y):
            return pixels[(y * stride + x) * scale] & 0xffffff

        targets = transfer_targets(pixel)
        side = transfer_side(pixel)
        select_tab(targets[1])
        win.shot("content", ready=lambda at: transfer_tabs(at, targets) == (False, True))
        select_tab(targets[0])
        win.shot("details", ready=lambda at: transfer_tabs(at, targets) == (True, False))
        # 分类的“全部”是第二组首项，位置随行高变化。键盘导航允许末项滚入视口。
        win.click(side, categories(initial, scale, side))
        key(win, "End")
        win.shot("category", ready=lambda at: transfer_category(at, side) == (False, True))
        win.show(825, 590)
        win.shot("narrow")
        win.show(1240, 840)
        key(win, "Alt_L", "o")
        win.show(890, 685, dialog=True)
        key(win, "Down")
        win.shot("download", ready=lambda at: settings_selection(at) == (False, True))
        key(win, "Up")
        win.shot("keyboard", ready=lambda at: settings_selection(at) == (True, False))
        win.click(52, 134)
        win.click(52, 50)
        win.shot("pointer")
        # GTK 使用最近一次按键计时，短暂保留焦点线。单独检查切回鼠标后的稳定状态。
        time.sleep(3.1)
        win.shot("settled")
        win.tab()
        win.shot("tab")


def categories(image, scale, side):
    pixels = image.get_data().cast("I")
    width = image.get_stride() // 4
    # 状态、分类、标签三个分组初始均选中首行。
    stripe = [pixels[(y * width + side) * scale] for y in range(810)]
    spans, y = {}, 0
    for color, lines in groupby(stripe):
        length = sum(1 for _ in lines)
        if 23 <= length <= 50 and y > 100:
            spans.setdefault(color, []).append(y + length // 2)
        y += length
    for points in spans.values():
        if len(points) >= 2 and points[0] < 175 and points[1] > 500:
            return points[1]
    raise ValueError("未找到分类列表的当前选区")


def xournal(conn, dest, scale):
    with launch(conn, dest, scale, ["xournalpp", "--disable-audio"], "gtk3") as win:
        parent = win.xid
        win.show(1240, 840)
        win.shot("workspace")
        win.show(830, 655)
        win.shot("narrow")
        win.show(1240, 840)
        choose_file(win)
        key(win, "Escape")
        win.return_from_dialog(parent)
        key(win, "Control_L", "q")
        # 正常退出时再发 SIGTERM 会触发紧急保存，甚至让两个退出流程相互等待。
        code = win.process.wait(timeout=10)
        if code:
            raise RuntimeError(f"Xournal++ 正常退出失败，退出码 {code}")


def loupe(conn, dest, scale):
    with launch(conn, dest, scale, ["loupe"], "libadwaita") as win:
        win.show(900, 660)
        choose_file(win)


def chooser_sidebar(at):
    # 文件选择器先映射空窗口，再创建左侧目录。等待主目录图标和文字均出现。
    def ink(left, right):
        return sum(at(x, y) != at(110, y) for x in range(left, right, 2) for y in range(54, 71, 2))
    return ink(15, 39) >= 4 and ink(42, 98) >= 4


def chooser_loaded(at):
    # GTK 的目录枚举异步完成。至少三行出现图标或文件名后才发送选择操作。
    # 按本行空白处取背景，不依靠选区、图标配色或某个固定的行高。
    def has_ink(y):
        background = at(400, y)
        return sum(at(x, y) != background for x in range(152, 245, 3)) >= 3

    bands = groupby(has_ink(y) for y in range(85, 288))
    return sum(1 for visible, rows in bands if visible and sum(1 for _ in rows) >= 4) >= 3


def choose_file(win):
    key(win, "Control_L", "o")
    win.show(940, 620, dialog=True)
    win.shot("opening", ready=chooser_sidebar)
    win.click(52, 62)
    win.show(940, 620)
    win.shot("chooser", ready=chooser_loaded)
    win.click(288, 98)
    key(win, "Down")
    win.move(352, 169)
    win.shot("selected", ready=chooser_loaded)


def editor_window(win):
    # Qt 5 切换启动窗口时会短暂没有已映射顶层。排除先出现的小工具窗和仍在重排的窗口。
    previous = None
    trace = []

    def main_editor():
        nonlocal previous
        candidates = [(xid, width, height) for xid, (width, height) in win.windows().items()]
        current = max(candidates, default=None, key=lambda row: row[1]*row[2])
        if not trace or trace[-1] != candidates:
            trace.append(candidates)
        stable = previous == current
        previous = current
        if stable and current and current[1] >= 500 * win.scale and current[2] >= 250 * win.scale:
            return current[0]

    try:
        return win.wait(main_editor)
    finally:
        (win.dest / "windows.json").write_text(json.dumps(trace, indent=2))


def curve(conn, dest, scale):
    with launch(conn, dest, scale, ["qmleasing-qt5"], "qt5") as win:
        win.xid = editor_window(win)
        win.show(1500, 800)
        win.shot("editor")
        win.click(1210, 50)
        key(win, "Control_L", "a")
        win.shot("duration")
        key(win, "Tab")
        win.shot("tab")


def kdeconnect(conn, dest, scale):
    with launch(conn, dest, scale, ["kdeconnect-app"], "qt6", "kirigami") as win:
        parent = win.xid
        win.show(945, 685)
        win.shot("devices")
        win.hold(600, 284, (600, 594))
        win.tab()
        win.shot("tab")
        win.show(945, 496)
        win.move(264, 472)
        time.sleep(.25)
        win.click(264, 472)
        win.show(900, 540, dialog=True)
        win.shot("settings", ready=lambda at: at(130, 100) == at(805, 100) != at(450, 100))
        win.show(495, 664)
        win.shot("narrow")
        win.x.XUnmapWindow(win.display, win.xid)
        win.xid = parent
        win.show(430, 664)
        win.shot("device-narrow")


def vlc(conn, dest, scale):
    files = []
    for n in range(1, 13):
        path = Path.home() / f"{n:02} 环境声.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 1, 8000, 0, "NONE", ""))
            wav.writeframes(bytes([128]) * (8000 * n))
        files.append(path)
    cmd = ["vlc", "-I", "qt", "--no-qt-privacy-ask", "--no-qt-system-tray", "--no-metadata-network-access",
           "--no-qt-recentplay", "--no-video", "--no-audio", "--aout=dummy", "--playlist-enqueue",
           "--no-playlist-autostart", *files]
    with launch(conn, dest, scale, cmd, "widgets") as win:
        win.show(1140, 740)
        key(win, "Control_L", "l")
        time.sleep(.45)
        win.show(960, 630)
        win.shot("list")
        win.click(305, 155)
        key(win, "Shift_L", "Down")
        key(win, "Shift_L", "Down")
        win.move(360, 270)
        win.shot("rows")
        win.show(600, 390)
        win.shot("narrow")


def nautilus(conn, dest, scale):
    dest.mkdir()
    folder = sample_folder(Path.home())
    subprocess.run(["gsettings", "set", "org.gnome.nautilus.preferences", "default-folder-viewer", "list-view"],
                   check=True)
    return take(conn, folder, scale, dest)


def main():
    dest, style, accent, scheme, factor, high, *apps = sys.argv[1:]
    home, dest = Path.home(), Path(dest)
    if (home != HOME or not dest.is_relative_to(core.ROOT / "build")
            or os.environ.get("GSETTINGS_BACKEND") != "keyfile" or not (home / "session.conf").is_file()
            or Path(os.environ["XDG_CONFIG_HOME"]) != home / "config" or Path(os.environ["XDG_DATA_HOME"]) != home / "data"):
        raise RuntimeError("请通过 tools/check-visual.sh --apps 启动隔离环境")
    conn = connect()
    scale, dark, contrast = int(factor), scheme == "dark", bool(int(high))
    os.environ.update(DBUS_SYSTEM_BUS_ADDRESS=os.environ["DBUS_SESSION_BUS_ADDRESS"], GDK_SCALE=factor,
                      QT_SCALE_FACTOR=factor)
    native = style == "native"
    settings(home, accent, dark, "Default", contrast)
    context = nullcontext() if native else deployment(home, Case(style, style, contrast), accent, dark)
    commands = {"qbittorrent": qbittorrent, "xournalpp": xournal, "loupe": loupe, "vlc": vlc,
                "qmleasing-qt5": curve, "kdeconnect-app": kdeconnect}
    data = {"errors": []}
    with context as folder:
        if not native:
            login()
        subprocess.run(["gsettings", "set", "org.gnome.desktop.interface", "cursor-blink", "false"], check=True)
        theme = ("HighContrastInverse" if dark else "HighContrast") if contrast else (
            "Adwaita" if native else folder.name)
        xsettings(conn, theme, scale)
        for app in ["nautilus", *([] if native else apps)]:
            try:
                if app == "nautilus":
                    data[app] = nautilus(conn, dest / app, scale)
                else:
                    commands[app](conn, dest / app, scale)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                traceback.print_exc()
                data["errors"].append(f"{app} {exc}")
    (dest / "measurements.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
