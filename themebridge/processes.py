# SPDX-License-Identifier: GPL-3.0-or-later
"""按需检查当前用户的 Linux 进程，只保留支持的框架和插件的映射证据。"""
from contextlib import contextmanager
from dataclasses import dataclass, replace
import os
from pathlib import Path
import re
import select
import stat
import time

from .core import BUNDLE, CATALOG, FRAMEWORKS, components
from .diagnostics import TAKEOVER_RESOURCES, assess_takeover
from .engines import GTK3_MODULE, GTK4_MODULE, QT_PLUGINS, REGISTRY
from .integration import deployed, source_bundle
from .qt_login import LOGIN_FILE, managed_login, session_check

_LIBRARIES = {
    b"libgtk-3": "gtk3", b"libgtk-4": "gtk4", b"libadwaita-1": "adw",
    b"libQt5Quick": "quick5", b"libQt6Quick": "quick6",
    b"libQt5Widgets": "qt5", b"libQt6Widgets": "qt6", b"libQt6QuickControls2": "quick",
    b"libKirigamiPlatform": "kirigami",
}
_LIBRARY = re.compile(rb"(lib.+)\.so(?:\.[0-9]+)*")
_GTK_MODULES = {"gtk3-module": GTK3_MODULE, "gtk4-module": GTK4_MODULE}
_MODULE_LABELS = {"gtk3-module": "GTK 3 事件模块", "gtk4-module": "GTK 4 控件模块"}
_PLUGIN_PATHS = {**QT_PLUGINS, **_GTK_MODULES}
_PLUGINS = {os.fsencode(Path(path).name): key for key, path in _PLUGIN_PATHS.items()}
_MAPPING = re.compile(rb"[0-9a-f]+-[0-9a-f]+ ([-r][-w][-x][ps]) [0-9a-f]+ "
                      rb"([0-9a-f]+):([0-9a-f]+) ([0-9]+) *(.*)\n")


def _qt_config(app):
    # 只比对本工具生成的登录文件，忽略其他来源的环境设置。
    try:
        state = app.state()
        if state:
            if "qt" not in deployed(state):
                return "未配置"
            path, text = managed_login(app.config, state)
        else:
            path = app.config / "environment.d" / LOGIN_FILE
            text = app.files().get(path)
            if text is None:
                return "未配置"
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(path, flags), "rb") as stream:
            info = os.fstat(stream.fileno())
            expected = text.encode()
            if (stat.S_ISREG(info.st_mode) and info.st_size == len(expected)
                    and stream.read(len(expected) + 1) == expected):
                return "已配置"
        return "未知（与受管文件不符）"
    except FileNotFoundError:
        return "未配置"
    except (OSError, RuntimeError, ValueError, TypeError, KeyError):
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
    for key, path in _GTK_MODULES.items():
        _, identity = _artifact(active / path)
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


# 启动刻度与 Linux /proc/<pid>/stat 的 starttime 同源。相同刻度不能推断先后。
@dataclass(frozen=True)
class LaunchMark:
    framework: str
    entry: str
    session: str | None
    ticks: int
    previous: tuple[int, int] | None
    selection: tuple[str, str]
    plugins: tuple[tuple[str, tuple[int, int]], ...]


def _plugin_ids(bundle):
    # 不读取映射给出的路径。只检查受管目录内已知的插件文件。
    return tuple((key, ident) for key, path in _PLUGIN_PATHS.items()
                 if (ident := _artifact(Path(bundle) / path)[1]) is not None)


def launch_mark(target):
    """在用户从相应入口打开应用前调用。可在升级前保留旧部署的文件身份。"""
    plugins = _plugin_ids(target.bundle)
    ticks = time.clock_gettime_ns(time.CLOCK_BOOTTIME) * os.sysconf("SC_CLK_TCK") // 1_000_000_000
    return LaunchMark(target.framework, target.entry, target.session, ticks, target.instance,
                      (target.theme, target.variant), plugins)


@contextmanager
def _owned_directory(pid, proc):
    if type(pid) is not int or not 0 < pid < 2**31:
        raise ValueError("PID 应为有效的正整数")
    path = proc / str(pid)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid():
            raise PermissionError
        yield fd
        current = path.lstat()
        if current.st_uid != os.getuid() or not os.path.samestat(info, current):
            raise ProcessLookupError
    finally:
        os.close(fd)


def _proc_file(fd, name):
    return os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb")


def _identity(fd, pid):
    with _proc_file(fd, "stat") as stream:
        data = stream.read(8192)
    # 第二项 comm 可含括号、空格和换行。只解析第一、三、二十二项。
    _, sep, tail = data.rpartition(b") ")
    fields = tail.split()
    if (not sep or not data.startswith(f"{pid} (".encode()) or not data.endswith(b"\n")
            or len(fields) < 20 or not fields[19].isdigit() or int(fields[19]) <= 0):
        raise ValueError("无法读取启动刻度")
    if fields[0] in (b"Z", b"X", b"x"):
        raise ProcessLookupError
    if fields[0] not in (b"R", b"S", b"D", b"T", b"t", b"I", b"W", b"P", b"K"):
        raise ValueError("无法识别进程状态")
    return pid, int(fields[19])


def process_identity(pid, *, proc=Path("/proc")):
    """仅定位本用户的活动进程。退出或不可访问时没有可绑定的实例。"""
    try:
        with _owned_directory(pid, proc) as fd:
            return _identity(fd, pid)
    except (OSError, ValueError):
        return None


def bind_instance(target, pid, *, proc=Path("/proc")):
    """每次绑定都开启新请求。应当在绑定后再采集同次检查的其他证据。"""
    return replace(target, instance=process_identity(pid, proc=proc))


def _instance_maps(target, before, proc):
    pid, _ = target.instance
    with _owned_directory(pid, proc) as fd:
        if _identity(fd, pid) != target.instance:
            raise ProcessLookupError
        current = _plugin_ids(target.bundle)
        index = {}
        for key, identity in current:
            index.setdefault(identity, set()).add(key)
        if before:
            for key, identity in before.plugins:
                if (key, identity) not in current:
                    index.setdefault(identity, set()).add("old-" + key)
        with _proc_file(fd, "maps") as stream:
            mapped = _mappings(stream, index)
        if current != _plugin_ids(target.bundle) or _identity(fd, pid) != target.instance:
            raise ProcessLookupError
    return current, mapped


def _age(target, before):
    if before is None:
        return None
    if before.previous == target.instance or target.instance[1] < before.ticks:
        return "resident"
    if target.instance[1] > before.ticks:
        return "new"
    return "unknown"


def _resources(target, current, mapped, evidence, age):
    _, loaded, uncertain = mapped
    seen = {item.stage for item in evidence}
    available = dict(current)
    for key in TAKEOVER_RESOURCES[target.framework]:
        if key not in _PLUGIN_PATHS:
            # GTK 可在读完后解除映射。只有目标实例的额外证据能确认其样式。
            if key not in seen:
                yield target.evidence(key, "unknown", "GTK 读取后可解除映射，无法仅凭文件映射确认当前样式")
            continue
        title = _MODULE_LABELS.get(key) or FRAMEWORKS[key] + " 插件"
        old = "old-" + key
        if key in uncertain or old in uncertain or (key in loaded and old in loaded):
            yield target.evidence(key, "unknown", title + "存在重名、混用或身份不明的映射")
        elif key not in available:
            yield target.evidence(key, "unknown", "无法核实本次部署的" + title + "文件")
        elif old in loaded:
            if age == "resident":
                yield target.evidence("instance", "restart", "原实例仍映射上次部署的" + title)
            else:
                yield target.evidence(key, "conflict", "目标进程映射的是上次部署的" + title)
        elif key not in loaded:
            yield target.evidence(key, "unknown", "未见目标" + title + "的可执行映射，无法判定实际回退")
        elif key == "quick":
            if key not in seen:
                yield target.evidence(key, "unknown", "已映射 Quick 配色模块，尚未核实实际控件样式")
        else:
            yield target.evidence(key, "match", title + "的可执行映射与本次部署文件一致")


def check_instance(target, *, before=None, evidence=(), proc=Path("/proc")):
    """复核已绑定的实际实例，合并同请求的外部实测。仅读取进程元数据和映射。"""
    def unknown(reason):
        # 目标已改变时，即使原请求有完整窗口记录也不能继续报告旧结论。
        return assess_takeover(target, [target.evidence("instance", "unknown", reason)])

    if target.instance is None:
        return unknown("目标进程已退出、权限不足或无法识别启动刻度")
    if target.session is None:
        return unknown("无法确认目标所属的登录会话")
    if before is not None and (before.framework, before.entry, before.session) != (
            target.framework, target.entry, target.session):
        return unknown("框架、入口或会话已变更，请从原入口重新检查")
    # 先完成可能耗时的外部检查，最后重新核对实例，避免在迭代证据期间目标已退出。
    checks = [item for item in evidence if item.target == target and item.stage != "instance"]
    try:
        current, mapped = _instance_maps(target, before, proc)
    except (FileNotFoundError, ProcessLookupError):
        return unknown("进程已退出、实例已更换或检查期间部署发生变化")
    except PermissionError:
        return unknown("进程不属于当前用户或没有读取目标映射的权限")
    except (OSError, ValueError, OverflowError):
        return unknown("无法读取完整的进程身份和映射")
    frameworks = mapped[0]
    required = {"libadwaita": {"gtk4", "adw"}, "kirigami": {"quick", "kirigami"}}
    if not required.get(target.framework, {target.framework}) <= frameworks or (
            target.framework == "gtk4" and "adw" in frameworks):
        return unknown("当前实例的控件库不足以确认所选框架")
    age = _age(target, before)
    if age:
        detail = {"new": "进程在本次入口操作之后启动", "resident": "入口操作前已存在同一实例",
                  "unknown": "启动刻度与入口操作重合，无法判断是否复用旧实例"}
        checks.append(target.evidence("instance", age, detail[age]))
    if (age == "resident" and before.previous == target.instance
            and before.selection != (target.theme, target.variant)
            and any(item.observed == before.selection for item in checks)
            and all(item.observed in (None, before.selection) for item in checks)):
        checks.append(target.evidence("instance", "restart", "同一旧实例的窗口仍在使用切换前的变体"))
    checks.extend(_resources(target, current, mapped, checks, age))
    return assess_takeover(target, checks)


def _results(frameworks, loaded, uncertain):
    results = []
    if "gtk3" in frameworks:
        results.append("GTK 3　未知（无法从映射确认 CSS）")
    if "gtk4" in frameworks or "adw" in frameworks:
        label = "GTK 4 / libadwaita" if "adw" in frameworks else "GTK 4"
        results.append(f"{label}　未知（无法从映射确认 CSS）")
    for key, label in _MODULE_LABELS.items():
        if key in uncertain:
            results.append(f"{label}　未知（无法核实模块文件身份）")
        elif key in loaded:
            results.append(f"{label}　已加载（仅确认可执行映射，控件效果待核实）")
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
