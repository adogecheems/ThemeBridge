# SPDX-License-Identifier: GPL-3.0-or-later
"""隔离启动真实应用，按变体并排核对整窗、操作和恢复结果。"""
import argparse
from html import escape
from itertools import product
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import cairo

from themebridge import core
from themebridge.engines import REGISTRY
from .app_checks import check, measure
from .cases import VARIANTS
from .check import prepare_output
from .compare import read_image
from .files import WIDE, NARROW

APPS = ("qbittorrent", "loupe", "xournalpp", "kdeconnect-app", "vlc", "qmleasing-qt5")
HOME = Path("/tmp/ThemeBridge")
GENERATOR = Path("/usr/lib/systemd/user-environment-generators/30-systemd-environment-d-generator")
BUS = """<busconfig>
  <type>session</type>
  <servicedir>services</servicedir>
  <listen>unix:tmpdir=/tmp</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*"/>
    <allow receive_sender="*"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""


def collect(dest, apps, style, accent, scheme, scale, contrast):
    """每一组都从空配置开始。来宾只能写入本次临时家目录与该组证据目录。"""
    dest.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=Path.home()) as tmp:
        home = Path(tmp)
        for name in ("data", "config", "state", "cache", "services"):
            (home / name).mkdir(mode=0o700)
        (home / "session.conf").write_text(BUS)
        if "kdeconnect-app" in apps:
            daemon = shutil.which("kdeconnectd")
            if not daemon:
                raise RuntimeError("缺少 kdeconnectd")
            (home / "services/org.kde.kdeconnect.service").write_text(
                f"[D-BUS Service]\nName=org.kde.kdeconnect\nExec={daemon}\n")
        (home / "Xauthority").touch(mode=0o600)
        # 使用稳定短路径，避免 Qt 本地套接字超长及临时目录名导致的布局漂移。
        env = dict(os.environ, HOME=str(HOME), TMPDIR="/tmp", XDG_RUNTIME_DIR="/tmp/runtime",
                   XDG_CURRENT_DESKTOP="GNOME", XDG_SESSION_TYPE="x11", LANG="zh_CN.UTF-8",
                   PYTHONDONTWRITEBYTECODE="1", GIO_USE_VFS="local", GIO_USE_NETWORK_MONITOR="base",
                   ADW_DISABLE_PORTAL="1", NO_AT_BRIDGE="1", GTK_USE_PORTAL="0",
                   QT_QPA_PLATFORM="xcb", QT_FONT_DPI="96", QT_FORCE_STDERR_LOGGING="1",
                   QML_DISABLE_DISK_CACHE="1", DBUS_SYSTEM_BUS_ADDRESS="disabled:")
        for name in ("DATA", "CONFIG", "STATE", "CACHE"):
            env[f"XDG_{name}_HOME"] = str(HOME / name.lower())
        xvfb = ["xvfb-run", "-a", "-f", HOME / "Xauthority", "-s", "-screen 0 3200x2200x24 -dpi 96 -noreset"]
        if "--auto-display" in subprocess.getoutput("xvfb-run --help"):
            xvfb[1:2] = ["-d", "-w", "0.3"]
        # 隐藏宿主的家目录。开发时容许从项目外的本地工具目录调用 Xvfb。
        binaries = {Path(shutil.which(name)).resolve() for name in ("xvfb-run", "xauth", "Xvfb")}
        mounts = [arg for path in sorted(binaries) if path.is_relative_to("/home") or path.is_relative_to("/tmp")
                  for arg in ("--ro-bind", path, path)]
        command = ["bwrap", "--unshare-net", "--unshare-pid", "--unshare-uts", "--hostname", "ThemeBridge",
                   "--die-with-parent", "--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev",
                   "--tmpfs", "/home", "--tmpfs", "/tmp", "--tmpfs", "/run",
                   "--perms", "0700", "--dir", "/tmp/runtime", "--ro-bind", core.ROOT, core.ROOT,
                   *mounts, "--bind", home, HOME, "--bind", dest, dest, "--chdir", core.ROOT,
                   *xvfb, "dbus-run-session", "--config-file", HOME / "session.conf", "--",
                   sys.executable, "-m", "tools.visual.app_windows", dest, style, accent, scheme,
                   str(scale), str(int(contrast)), *apps]
        with (dest / "session.log").open("w") as log:
            subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=240, check=True)
    return measurements(dest, apps if style != "native" else (), scale)


def measurements(dest, apps, scale):
    data = json.loads((dest / "measurements.json").read_text())
    try:
        for name, canvas in (("list", WIDE), ("multi", WIDE), ("search", NARROW)):
            read_image(dest / "nautilus" / f"{name}.png", scale, canvas)
    except (OSError, ValueError, cairo.Error) as exc:
        data["errors"].append(f"Nautilus 参照图不完整，{exc}")
        data.pop("nautilus", None)
    for app in apps:
        try:
            data[app] = measure(dest / app, scale)
        except (OSError, ValueError, cairo.Error) as exc:
            data["errors"].append(f"{app} 采集或测量不完整，{exc}")
    return data


def verify_archive(source, apps, accents, schemes, scales, contrast):
    """按指定计划核对旧采集范围，原始错误与实窗均保留。"""
    data = json.loads((source / "results.json").read_text())
    expected = {f"{accent}/{scheme}/{scale}x/{style}"
                for accent, scheme, scale, style in product(accents, schemes, scales, ("native", *VARIANTS))}
    if (data.get("complete") is not True or data["apps"] != list(apps)
            or data["high_contrast"] is not contrast or set(data["cases"]) != expected
            or any(group["errors"] for group in data["cases"].values())):
        raise ValueError("原始采集不完整或范围与请求不符")
    return data["errors"]


def report(root, data, source=None):
    (root / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    source = source or root
    groups = {}
    for case in data["cases"]:
        group, style = case.rsplit("/", 1)
        for file in sorted((source / case).glob("*/*.png")):
            name = file.relative_to(source / case).as_posix()
            groups.setdefault((group, name), {})[style] = os.path.relpath(file, root)
    title = "真实应用对照"
    page = [f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{title}</title>
<style>body{{font:15px/1.5 system-ui;margin:2rem;color-scheme:light dark;background:Canvas;color:CanvasText}}
section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:1rem}}
a{{color:LinkText}}img{{width:100%;display:block}}h2{{border-block-start:1px solid #8886;padding-top:1rem;font-size:1rem}}
li{{overflow-wrap:anywhere}}small{{font-weight:normal}}</style><h1>{title}</h1>
<p>已采集 {len(data['cases'])} 组，异常 {len(data['errors'])} 项。点击截图查看原图。
<a href="results.json">加载、尺寸、取色及错误记录</a></p>"""]
    if "original" in data:
        link = escape(data["original"] + "/index.html")
        page.append(f'<p>离线复核，保留<a href="{link}">原始采集与当时结论</a>。没有重新启动应用。</p>')
    if not data["complete"]:
        page.append("<strong>尚未完成全部采集</strong>")
    if data["errors"]:
        page.append("<ul>" + "".join(f"<li>{escape(error)}</li>" for error in data["errors"]) + "</ul>")
    for (group, name), pictures in sorted(groups.items()):
        page.append(f"<h2>{escape(name)} <small>{escape(group)}</small></h2><section>")
        for style, path in pictures.items():
            label = "未加载主题" if style == "native" else core.STYLES[style]["name"]
            page.append(f'<a href="{escape(path)}">{escape(label)}<img loading="lazy" alt="{escape(label)}" '
                        f'src="{escape(path)}"></a>')
        page.append("</section>")
    (root / "index.html").write_text("\n".join(page) + "</html>")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--audit", type=Path, help="按相同范围重读旧采集的原图与加载证据，不覆盖原报告")
    parser.add_argument("--app", choices=APPS, nargs="+", default=APPS, help="默认全测，另取 Nautilus 作为参照")
    parser.add_argument("--accent", choices=core.ACCENTS, nargs="+", default=["pink"])
    parser.add_argument("--scale", type=int, choices=(1, 2), nargs="+", default=[1, 2])
    parser.add_argument("--scheme", choices=("light", "dark"), nargs="+", default=["light", "dark"])
    parser.add_argument("--high-contrast", action="store_true", help="应用后打开系统高对比度，对照标准")
    args = parser.parse_args()
    if "xournalpp" in args.app and "loupe" not in args.app:
        args.app = ["loupe", *args.app]
    source = args.audit.resolve() if args.audit else None
    original = None
    if source:
        try:
            original = verify_archive(source, args.app, args.accent, args.scheme, args.scale, args.high_contrast)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            parser.error(str(exc))
    required = ["bwrap", "dbus-run-session", "xvfb-run", "Xvfb", "xauth", "nautilus", *args.app]
    if not source and (missing := [name for name in required if not shutil.which(name)]):
        parser.error("缺少实测程序 " + "、".join(missing))
    if not source and not GENERATOR.is_file():
        parser.error("缺少 systemd 登录环境生成器")
    if not source and "kdeconnect-app" in args.app and REGISTRY["kirigami"].probe(core.BUNDLE, "")["status"] != "ready":
        parser.error("请先构建 Kirigami 扩展")
    root = args.output.resolve()
    prepare_output(Path.home(), root)
    data = dict(cases={}, errors=[], complete=False, high_contrast=args.high_contrast, apps=args.app)
    if source:
        data.update(original=os.path.relpath(source, root), originalErrors=original)
    for accent, scheme, scale in product(args.accent, args.scheme, args.scale):
        group = f"{accent}/{scheme}/{scale}x"
        reference = {}
        for style in ("native", *VARIANTS):
            case = f"{group}/{style}"
            print(case, flush=True)
            try:
                if source:
                    info = measurements(source / case, args.app if style != "native" else (), scale)
                else:
                    info = collect(root / case, args.app, style, accent, scheme, scale, args.high_contrast)
                data["cases"][case] = info
                reference[style] = info
                errors = check(reference, args.app, style, accent, scheme == "dark", args.high_contrast)
                data["errors"].extend(f"{case} {error}" for error in errors)
            except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as exc:
                reason = str(exc) if not isinstance(exc, subprocess.SubprocessError) else "采集未成功"
                data["errors"].append(f"{case} {reason}，见 {case}/session.log")
            report(root, data, source)
    expected = len(args.accent) * len(args.scheme) * len(args.scale) * (len(VARIANTS) + 1)
    data["complete"] = len(data["cases"]) == expected and not any(c["errors"] for c in data["cases"].values())
    report(root, data, source)
    print(root / "index.html")
    if data["errors"]:
        raise SystemExit("\n".join(data["errors"]))


if __name__ == "__main__":
    main()
