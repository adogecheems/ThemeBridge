# SPDX-License-Identifier: GPL-3.0-or-later
"""按需检查当前用户的 Linux 进程，只保留支持的框架和插件的映射证据。"""
import os
from pathlib import Path
import re
import select
import stat

from .core import BUNDLE, CATALOG, FRAMEWORKS, components
from .engines import QT_PLUGINS, REGISTRY
from .integration import source_bundle
from .qt_login import session_check

_LIBRARIES = {
    b"libgtk-3": "gtk3", b"libgtk-4": "gtk4", b"libadwaita-1": "adw",
    b"libQt5Quick": "quick5", b"libQt6Quick": "quick6",
    b"libQt5Widgets": "qt5", b"libQt6Widgets": "qt6", b"libQt6QuickControls2": "quick",
    b"libKirigamiPlatform": "kirigami",
}
_LIBRARY = re.compile(rb"(lib.+)\.so(?:\.[0-9]+)*")
_PLUGINS = {os.fsencode(Path(path).name): key for key, path in QT_PLUGINS.items()}
_MAPPING = re.compile(rb"[0-9a-f]+-[0-9a-f]+ ([-r][-w][-x][ps]) [0-9a-f]+ "
                      rb"([0-9a-f]+):([0-9a-f]+) ([0-9]+) *(.*)\n")


def _qt_config(app):
    # 只比对本工具生成的登录文件，忽略其他来源的环境设置。
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(app.environment, flags), "rb") as stream:
            info = os.fstat(stream.fileno())
            text = app.files(app.state()).get(app.environment)
            if text is None:
                return "未配置"
            expected = text.encode()
            if (stat.S_ISREG(info.st_mode) and info.st_size == len(expected)
                    and stream.read(len(expected) + 1) == expected):
                return "已配置"
        return "未知（与受管文件不符）"
    except FileNotFoundError:
        return "未配置"
    except (OSError, RuntimeError, ValueError):
        return "未知（无法核对登录文件）"


def _artifact(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return "缺失", None
    except OSError:
        return "未知", None
    if not stat.S_ISREG(info.st_mode) or not info.st_size:
        return "文件无效", None
    return "已构建", (info.st_dev, info.st_ino)


def _local(app, current):
    entry = CATALOG.identify(current["gtk-theme"])
    style, accent, dark = entry or (CATALOG.default, "blue", False)
    files = components(BUNDLE, accent, dark, style)
    lines = ["本地构建（检查入口文件）"]
    plugins = {}
    try:
        active = source_bundle(app.data)
    except (OSError, RuntimeError, ValueError):
        active = BUNDLE
    for key, path in files.items():
        built, local = _artifact(path)
        if built == "缺失" and REGISTRY[key].optional:
            built = "未安装可选扩展"
        lines.append(f"  {FRAMEWORKS[key]}　{built}")
        if key in QT_PLUGINS:
            _, deployed = _artifact(active / QT_PLUGINS[key])
            for identity in (local, deployed):
                if identity:
                    plugins.setdefault(identity, set()).add(key)
    gtk = "已配置" if entry else "未配置"
    if not entry and current["gtk-theme"].startswith("ThemeBridge-"):
        gtk = "未知（当前目录无法识别所选主题）"
    config = _qt_config(app)
    lines.extend([f"GNOME 主题选择　{gtk}", f"Qt Widgets 和 Quick 登录文件　{config}"])
    if config == "已配置":
        lines.append("Qt 当前环境　" + session_check(active, os.environ).details)
    if app.desktop.high_contrast:
        lines.append("系统高对比度已开启，配色可能被覆盖")
    return lines, plugins


def _mappings(stream, plugins):
    frameworks, loaded, uncertain = set(), set(), set()
    for line in stream:
        match = _MAPPING.fullmatch(line)
        if not match:
            raise ValueError("映射不完整")
        permissions, major, minor, inode, path = match.groups()
        if b"x" not in permissions or inode == b"0":
            continue
        # 不打开映射中出现的路径，也不保留地址和无关文件名。
        name = path.rsplit(b"/", 1)[-1].removesuffix(b" (deleted)")
        library = _LIBRARY.fullmatch(name)
        framework = _LIBRARIES.get(library[1]) if library else None
        if framework:
            frameworks.add(framework)
        # 硬链接可能使用任意名称。多个插件或控件库共用同一文件时无法归属。
        identity = os.makedev(int(major, 16), int(minor, 16)), int(inode)
        keys = plugins.get(identity)
        if keys:
            if len(keys) == 1 and not framework:
                loaded.update(keys)
            else:
                uncertain.update(keys)
        elif not framework:
            # 更新后旧映射可能保留原名，也可能带有 .old 等备份后缀。
            for filename, key in _PLUGINS.items():
                if name == filename or name.startswith(filename + b"."):
                    uncertain.add(key)
                    break
    return frameworks, loaded, uncertain


def _results(frameworks, loaded, uncertain):
    results = []
    if "gtk3" in frameworks:
        results.append("GTK 3　未知（无法从映射确认 CSS）")
    if "gtk4" in frameworks or "adw" in frameworks:
        label = "GTK 4 / libadwaita" if "adw" in frameworks else "GTK 4"
        results.append(f"{label}　未知（无法从映射确认 CSS）")
    for key in QT_PLUGINS:
        if key in uncertain:
            status = "未知（无法核实插件文件身份）"
        elif key in loaded:
            status = "已加载（匹配插件的可执行映射）"
        elif key not in frameworks:
            continue
        elif ((key == "qt6" and frameworks.intersection({"quick", "quick6"}))
              or (key == "qt5" and "quick5" in frameworks)):
            # qml6 本身也会链接 Widgets，不能据此认定应用用了 Widgets。
            status = "未知（可能是 Quick 的间接依赖）"
        else:
            status = "未加载（未见对应插件的可执行映射）"
        results.append(f"{FRAMEWORKS[key]}　{status}")
    return results


def _inspect(directory, plugins):
    # 通过同一个目录描述符读取，避免进程退出后误读复用该 PID 的新进程。
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if os.fstat(fd).st_uid != os.getuid():
            return None
        with os.fdopen(os.open("maps", os.O_RDONLY, dir_fd=fd), "rb") as stream:
            results = _results(*_mappings(stream, plugins))
        if not results:
            return []
        with os.fdopen(os.open("comm", os.O_RDONLY, dir_fd=fd), "rb") as stream:
            name = stream.readline(64).decode(errors="replace").strip()
        name = "".join(c if c.isprintable() and c != "\u00b7" else " " for c in name)
        return [f"PID {directory.name}　{name}", *("  " + result for result in results)]
    finally:
        os.close(fd)


def _scan(plugins, pid, proc):
    if pid is None:
        try:
            targets = sorted((p for p in proc.iterdir() if p.name.isdecimal()), key=lambda p: int(p.name))
        except OSError:
            return ["未知（无法列出 /proc 进程）"]
    else:
        targets = [proc / str(pid)]
    lines = []
    skipped = 0
    for target in targets:
        try:
            rows = _inspect(target, plugins)
            if rows:
                lines.extend(rows)
                continue
            if pid is None:
                continue
            reason = "不属于当前用户或不可访问" if rows is None else "未识别支持的控件库或映射为空"
        except (FileNotFoundError, ProcessLookupError):
            reason = "进程已退出或不可见"
        except (OSError, ValueError):
            reason = "无法读取完整的进程映射或名称"
        if pid is not None:
            return [f"PID {pid}　未知（{reason}）"]
        skipped += 1
    if not lines:
        lines.append("未发现可识别的应用")
    if skipped:
        lines.append(f"另有 {skipped} 个进程状态未知（已退出或无法读取）")
    return lines


def wait_for_exit(pid, ready, *, timeout=30):
    """仅等待指定的当前用户进程，pidfd 始终指向同一进程，不发送信号。"""
    if not hasattr(os, "pidfd_open"):
        raise RuntimeError("本机不支持等待进程退出，请稍后重新检查。")
    try:
        fd = os.pidfd_open(pid)
    except ProcessLookupError:
        raise RuntimeError(f"PID {pid} 已退出或不可见。") from None
    except OSError:
        raise RuntimeError(f"无法等待 PID {pid} 退出，请稍后重新检查。") from None
    try:
        poller = select.poll()
        poller.register(fd, select.POLLIN)
        try:
            owned = Path(f"/proc/{pid}").stat().st_uid == os.getuid()
        except OSError:
            owned = False
        # pidfd 打开后 PID 可能已被复用，不能依据新进程的归属为原进程报告结果。
        if not owned or poller.poll(0):
            raise RuntimeError(f"PID {pid} 已退出或无法确认属于当前用户。")
        ready()
        events = poller.poll(timeout * 1000)
        if not events:
            raise RuntimeError(f"等待 {timeout} 秒后，PID {pid} 仍在运行。")
        if not events[0][1] & select.POLLIN:
            raise RuntimeError(f"无法确认 PID {pid} 是否已退出。")
    finally:
        os.close(fd)


def report(app, current, pid=None, *, proc=Path("/proc")):
    lines, plugins = _local(app, current)
    lines.append("进程快照（只确认插件映射，无法判断实际控件外观）")
    lines.extend(_scan(plugins, pid, proc))
    lines.append("用 themebridge status 在独立进程中检查主题和回退原因。")
    target = pid if pid is not None else "PID"
    lines.append(f"若外观未更新，请先保存工作。用 themebridge processes --pid {target} --wait 等待应用退出。")
    return "\n".join(lines)
