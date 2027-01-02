# SPDX-License-Identifier: GPL-3.0-or-later
"""固定普通程序、入口和阶段。每个窗口对应唯一目录。"""
from pathlib import Path
import shutil

from themebridge.engines import GTK3_MODULE, GTK4_MODULE, QT_PLUGINS

from .routes import CASES, DESKTOP, FRAMEWORKS, PROGRAM, ROUTES, describe
from ..contract import HOME, ROOT, digest

PLUGINS = dict(QT_PLUGINS, gtk3=GTK3_MODULE, gtk4=GTK4_MODULE)

PHASES = {"before": None, "soft": "soft", "enhanced": "enhanced", "restored": None}
SIZES = {"xournalpp": (1120, 740), "rygel-preferences": (580, 540), "vlc": (960, 620),
         "qmleasing-qt5": (1500, 800), "checklist": (560, 440), "mediawriter": (880, 560)}


def plan(profile, apps, entries):
    if profile not in ("clean", "existing") or not apps or len(set(apps)) != len(apps):
        raise ValueError("场景、应用或顺序无效")
    if "mediawriter" in apps and len(apps) != 1:
        raise ValueError("第三方 Quick 副本请单独采集")
    cases = [(app, entry) for app, entry in CASES if app in apps and (not entries or entry in entries)]
    if (not set(apps) <= ROUTES.keys() or set(apps) != {app for app, _ in cases}
            or entries is not None and (len(set(entries)) != len(entries)
                                         or set(entries) != {entry for _, entry in cases})):
        raise ValueError("启动入口与程序不匹配")
    return [dict(application=app, framework=FRAMEWORKS[app], entry=entry, phase=phase,
                 account="fresh" if profile == "clean" else "existing", style=style)
            for phase, style in PHASES.items() for app, entry in cases]


def command(app, entry, root=ROOT):
    spec = describe(app, entry, HOME)
    if entry == "menu":
        return ["gtk-launch", spec["appId"]]
    if entry == "file":
        return spec["argv"]
    argv = spec["argv"]
    if app == "checklist":
        argv[-1] = str(Path(root) / PROGRAM.relative_to(ROOT))
    return ["bash", "--noprofile", "--norc", "-c", 'exec "$@"', "bash", *argv]


def folder(row):
    return "-".join(row[key] for key in ("phase", "application", "entry"))


def sources(apps, *, mediawriter_root=None):
    files = {key: ROOT / "build/bundle" / relative for key, relative in PLUGINS.items()}
    if mediawriter_root is not None and list(apps) != ["mediawriter"]:
        raise ValueError("仅第三方 Quick 实测使用应用副本")
    for app in apps:
        if app == "mediawriter":
            from .mediawriter import programs
            files.update(programs(mediawriter_root))
            continue
        command_name = describe(app, "terminal", HOME)["argv"][0]
        binary = shutil.which(command_name)
        if not binary:
            raise RuntimeError(f"缺少应用 {command_name}")
        files[app] = Path(binary).resolve()
        if DESKTOP[app]:
            files[DESKTOP[app]] = Path("/usr/share/applications") / DESKTOP[app]
    if "checklist" in apps:
        files["Checklist.qml"] = PROGRAM
    if "xournalpp" in apps:
        files["xournalpp-wrapper"] = Path("/usr/bin/xournalpp-wrapper")
    if "vlc" in apps:
        files["vlc-qt"] = Path("/usr/lib/vlc/plugins/gui/libqt_plugin.so")
    return {name: digest(path) for name, path in files.items()}
