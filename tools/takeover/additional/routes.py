# SPDX-License-Identifier: GPL-3.0-or-later
"""系统应用和普通 QML 程序的日常入口。客体与 X11 沙箱共用。"""
import gzip
import os
from pathlib import Path
import subprocess
import wave

FRAMEWORKS = {"xournalpp": "gtk3", "rygel-preferences": "gtk4", "vlc": "qt6", "qmleasing-qt5": "qt5", "checklist": "quick",
              "mediawriter": "quick"}
ROUTES = {"xournalpp": ["menu", "terminal", "file"], "rygel-preferences": ["terminal"],
          "vlc": ["menu", "terminal", "file"], "qmleasing-qt5": ["terminal"], "checklist": ["terminal"]}
DEFAULT_APPS = tuple(ROUTES)
# 测试机通常未安装该程序。仅在明确提供隔离副本时列入计划。
ROUTES["mediawriter"] = ["menu", "terminal"]
CASES = tuple((app, entry) for app, entries in ROUTES.items() for entry in entries)
DESKTOP = {"xournalpp": "com.github.xournalpp.xournalpp.desktop", "vlc": "vlc.desktop",
           "rygel-preferences": "rygel-preferences.desktop", "checklist": None, "qmleasing-qt5": None,
           "mediawriter": "org.fedoraproject.MediaWriter.desktop"}
FILES = {"xournalpp": ("notes.xopp", "application/x-xopp"), "vlc": ("silence.wav", "audio/vnd.wave")}
PROGRAM = Path(__file__).resolve().with_name("Checklist.qml")
NOTE = b"""<?xml version="1.0" standalone="no"?>
<xournal creator="Xournal++ 1.2.8" fileversion="4">
<title>Notes</title>
<page width="595" height="842">
<background type="solid" color="white" style="plain"/>
<layer>
<stroke tool="pen" color="#21786aff" width="8">120 90 160 130 220 55</stroke>
</layer>
</page>
</xournal>
"""


def describe(app, entry, home):
    if (app, entry) not in CASES:
        raise ValueError("程序与入口不匹配")
    exe = {"checklist": "qml", "qmleasing-qt5": "qmleasing"}.get(app, app)
    query = filename = mime = None
    if entry == "file":
        name, mime = FILES[app]
        filename = str(home / name)
        argv = ["gio", "open", filename]
    elif entry == "menu":
        query = {"xournalpp": "xournal", "vlc": "vlc", "mediawriter": "Fedora Media Writer"}[app]
        argv = []
    else:
        argv = ["qml6", str(PROGRAM)] if app == "checklist" else [app]
    return dict(exe=exe, appId=DESKTOP[app], query=query, argv=argv, mime=mime, file=filename)


def _fixtures(home, config):
    # 仅在临时账号首次运行前设置隐私选项和虚拟音频输出，不更改应用的主题或插件。
    for name in ("Music", "Pictures", "Videos"):
        (home / name).mkdir(exist_ok=True)
    user_dirs = config / "user-dirs.dirs"
    if not user_dirs.exists():
        user_dirs.write_text("".join(f'XDG_{name.upper()}_DIR="$HOME/{name}"\n'
                                     for name in ("Music", "Pictures", "Videos")))
    directory = config / "vlc"
    directory.mkdir()
    (directory / "vlcrc").write_text(
        "[qt]\nqt-privacy-ask=0\nqt-system-tray=0\nqt-recentplay=0\n"
        "[core]\nmetadata-network-access=0\naout=dummy\n")
    (home / "notes.xopp").write_bytes(gzip.compress(NOTE, mtime=0))
    with wave.open(str(home / "silence.wav"), "wb") as stream:
        stream.setparams((1, 1, 8000, 0, "NONE", ""))
        stream.writeframes(b"\x80" * (8000 * 90))
    for app, (_, mime) in FILES.items():
        subprocess.run(["gio", "mime", mime, DESKTOP[app]], check=True, capture_output=True, timeout=15)


def prepare(home):
    """GNOME 客体只允许在两个预设的登录账号中运行。"""
    if ("themebridge.test=disposable" not in Path("/proc/cmdline").read_text().split()
            or (os.getuid(), str(home)) not in ((1001, "/home/fresh"), (1002, "/home/existing"))
            or Path.home() != home or os.environ.get("XDG_CONFIG_HOME", str(home / ".config")) != str(home / ".config")):
        raise RuntimeError("需要隔离测试桌面账号")
    _fixtures(home, home / ".config")
