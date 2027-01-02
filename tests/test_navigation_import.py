# SPDX-License-Identifier: GPL-3.0-or-later
"""部署后由 Qt 5 和 Qt 6 读取选择记录，逐项对照与 GTK 共用的主题求值。"""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from themebridge.catalog import Catalog
from themebridge.definition import resolve_theme
from themebridge.navigation_runtime import compile_navigation, compile_settings
from themebridge.packages import register

ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / "engines/themebridge-qt/common"


def compile_probe(target, qt):
    if not all(shutil.which(cmd) for cmd in ("pkg-config", "c++", "qmake6" if qt == 6 else "moc-qt5")):
        raise unittest.SkipTest(f"缺少 Qt {qt} 编译环境")
    flags = subprocess.run(["pkg-config", "--cflags", "--libs", f"Qt{qt}Gui", "gio-2.0"],
                           capture_output=True, text=True)
    if flags.returncode:
        raise unittest.SkipTest(f"缺少 Qt {qt} Gui 或 gio 开发文件")
    moc = "moc-qt5"
    if qt == 6:
        libexec = subprocess.check_output(["qmake6", "-query", "QT_HOST_LIBEXECS"], text=True).strip()
        moc = Path(libexec) / "moc"
    meta = target.with_suffix(".cpp")
    subprocess.run([moc, COMMON / "theme.h", "-o", meta], check=True)
    subprocess.run(["c++", "-std=c++17", "-fPIC", "-I", COMMON, ROOT / "tests/fixtures/navigation_profile.cpp",
                    COMMON / "theme.cpp", COMMON / "profile.cpp", meta, *shlex.split(flags.stdout),
                    "-o", target], check=True)


class NavigationImportTests(unittest.TestCase):
    def test_qt_and_selected_theme_agree(self):
        tokens = json.loads((ROOT / "tokens.json").read_text())
        with TemporaryDirectory() as home:
            env = dict(HOME=home, XDG_DATA_HOME=home, XDG_RUNTIME_DIR=home, PATH=os.environ["PATH"],
                       GSETTINGS_BACKEND="memory", DBUS_SESSION_BUS_ADDRESS="disabled:")
            path = Path(home) / "themebridge/.themebridge-integration.json"
            path.parent.mkdir()
            for qt in (5, 6):
                probe = Path(home) / f"qt{qt}"
                compile_probe(probe, qt)
                for file in ("builtins/adwaita", "examples/paper", "examples/harbor", "tests/fixtures/navigation"):
                    raw = json.loads((ROOT / (file + ".tbtheme")).read_text())
                    if raw["id"] == "navigation":
                        raw["defaults"]["controls"]["navigation"]["states"] = {
                            "hover": {"fill": "@base", "icon": "#cedfed"},
                            "selected": {"focus": "@accent", "text": "#123456"}}
                        raw["variants"]["wide"]["controls"]["button"] = {"background": {"dark": "#09101a"}}
                    catalog = Catalog(tokens)
                    register(catalog, raw, builtin=raw["id"] == "adwaita")
                    resolved = resolve_theme(raw, tokens)
                    for key in catalog.styles:
                        selection = catalog.selection(key)
                        path.write_text(json.dumps(dict(version=1, selection=selection)))
                        selected = resolved[selection["variant"]]
                        result = subprocess.check_output([probe], env=env, timeout=20).splitlines()
                        self.assertEqual(len(result), len(tokens["accents"]) * 4)
                        for line in result:
                            row = json.loads(line)
                            args = tokens["accents"][row["accent"]], row["mode"], row["contrast"]
                            with self.subTest(qt=qt, style=key, accent=row["accent"], mode=row["mode"],
                                              contrast=row["contrast"]):
                                self.assertEqual(row["field"], "")
                                self.assertEqual(row["reason"], "high-contrast" if row["contrast"] else "")
                                self.assertEqual(row["layout"], compile_settings(selected, *args))
                                self.assertEqual(row["navigation"], compile_navigation(selected, *args))
                # 恢复或者记录损坏都不应继续使用上一次结果。
                for data in ("{}", None):
                    if data is None:
                        path.unlink()
                    else:
                        path.write_text(data)
                    rows = subprocess.check_output([probe], env=env, timeout=20).splitlines()
                    for row in map(json.loads, rows):
                        self.assertEqual((row["layout"], row["navigation"]), ({}, {}))
