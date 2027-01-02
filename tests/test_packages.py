# SPDX-License-Identifier: GPL-3.0-or-later
"""验证主题交换和应用过程，所有用户数据均在临时目录。"""
from contextlib import redirect_stderr
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from themebridge import APP_ID
from themebridge.catalog import load_catalog
from themebridge.packages import LIMIT, load_themes, save_theme
from themebridge.rules import ACCENTS
from tools.stage_package import stage_package

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/harbor.tbtheme"
FIRST = "user-harbor-daybreak"
SECOND = "user-harbor-swell"


class PackageTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.library = self.home / "themes"
        self.builtins = load_catalog(ROOT)
        self.source = self.home / "文件名与标识无关.tbtheme"
        self.data = json.loads(SAMPLE.read_text())

    def save(self, data):
        self.source.write_text(json.dumps(data))
        return save_theme(self.builtins, self.library, self.source)

    def test_reload_and_repeat(self):
        catalog, first = self.save(self.data)
        self.source.unlink()
        self.assertEqual(first, FIRST)
        self.assertNotIn(first, self.builtins.styles)
        self.assertEqual(catalog.families["海港"], {FIRST: "晨潮", SECOND: "涌浪"})
        self.assertEqual(catalog.profiles[FIRST]["palette"], self.data["defaults"]["palette"])
        self.assertEqual(catalog.resolve(SECOND)["metrics"]["radius"], 16)
        self.assertEqual(catalog.identify("ThemeBridge-user-harbor-swell-pink-dark"), (SECOND, "pink", True))
        saved = self.library / "harbor.tbtheme"
        info = saved.stat()
        self.assertEqual(self.save(self.data)[1], FIRST)
        self.assertEqual(info.st_ino, saved.stat().st_ino)
        self.assertEqual(load_themes(self.builtins, self.library).profiles, catalog.profiles)

    def test_custom_palette_with_system_accent_and_inherited_sizes(self):
        for colors in self.data["defaults"]["palette"].values():
            del colors["accent"], colors["ink"]
        self.data["variants"] = {"regular": {"name": "常规", "mix": {"surface": 29}}}
        catalog, first = self.save(self.data)
        profile = catalog.profiles[first]
        self.assertNotIn("accent", profile["palette"]["light"])
        self.assertEqual(profile["metrics"], self.builtins.tokens["metrics"])
        self.assertEqual(profile["mix"], {**self.builtins.tokens["mix"], "surface": 29})

    def test_version_one_is_rejected_before_layout_validation_and_skipped_on_reload(self):
        old = self.data | {"version": 1, "id": "old"}
        old["palette"] = old.pop("defaults")["palette"]
        raw = json.dumps(old, indent=2).encode()
        self.source.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, "version.*不受支持.*2"):
            save_theme(self.builtins, self.library, self.source)
        self.assertEqual(self.source.read_bytes(), raw)
        self.assertFalse(self.library.exists())
        self.library.mkdir()
        original = self.library / "old.tbtheme"
        original.write_bytes(raw)
        with redirect_stderr(io.StringIO()) as errors:
            self.save(self.data)
            catalog = load_themes(self.builtins, self.library)
        self.assertIn("跳过 old.tbtheme", errors.getvalue())
        self.assertIn("version 不受支持", errors.getvalue())
        self.assertIn(FIRST, catalog.styles)
        self.assertNotIn("user-old-daybreak", catalog.styles)
        self.assertEqual(original.read_bytes(), raw)

    def test_registration_resolves_defaults_and_only_deploys_explicit_controls(self):
        sample = json.loads((ROOT / "tests/fixtures/lakeside.tbtheme").read_text())
        sample["defaults"].update(drawingStyle="native", mix={"hover": 9})
        variant = sample["variants"]["water"]
        variant.update(palette={"dark": {"button": "#112233"}}, metrics={"radius": 11})
        catalog, mist = self.save(sample)
        water = catalog.profiles["user-lakeside-water"]
        self.assertEqual(water["version"], 2)
        self.assertEqual(water["drawingStyle"], "native")
        self.assertEqual(water["mix"]["hover"], 9)
        self.assertEqual(water["metrics"]["radius"], 11)
        self.assertEqual(water["palette"]["dark"]["button"], "#112233")
        self.assertEqual(water["controls"]["button"]["background"], {"dark": "#314b60", "light": "#b9def5"})
        self.assertEqual(catalog.profiles[mist]["controls"]["button"]["background"], {"dark": "#314b60"})
        self.assertEqual(set(catalog.profiles["standard"]["controls"]), {"navigation"})

    def test_conflicts_are_not_overwritten(self):
        self.save(self.data)
        saved = self.library / "harbor.tbtheme"
        before = saved.read_bytes()
        for edit in ({"name": "改名"}, {"id": "ocean"}, {"name": "Adwaita", "id": "new"}):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.save({**self.data, **edit})
        self.assertEqual(saved.read_bytes(), before)
        self.assertEqual([saved], list(self.library.iterdir()))

    def test_invalid_theme_does_not_publish_any_variant(self):
        for key, value in (("format", "Other"), ("version", 1), ("version", True), ("id", "../bad"),
                           ("name", "bad\nname"), ("variants", {}), ("variants.swell.name", "晨潮"),
                           ("variants.swell.metrics.radius", True), ("variants.swell.mix.selected", 101),
                           ("variants.swell.css", "@import url(file:///tmp/theme.css)"),
                           ("defaults.palette.light.window", "red"), ("defaults.palette.dark.ink", None)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                data = deepcopy(self.data)
                path = key.split(".")
                section = data
                for field in path[:-1]:
                    section = section[field]
                section[path[-1]] = value
                self.save(data)
        for content in (b'{"format":"a","format":"b"}', b"\xff", b"[" * 4000, b" " * (LIMIT + 1)):
            with self.assertRaises(ValueError):
                self.source.write_bytes(content)
                save_theme(self.builtins, self.library, self.source)
        self.assertFalse(list(self.library.glob("*")))

    def test_partial_write_and_foreign_path(self):
        with patch("themebridge.packages.os.link", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.save(self.data)
        self.assertFalse(list(self.library.iterdir()))
        saved = self.library / "harbor.tbtheme"
        saved.symlink_to(self.source)
        with redirect_stderr(io.StringIO()), self.assertRaises(ValueError):
            self.save(self.data)
        self.assertTrue(saved.is_symlink())
        saved.unlink()
        self.save(self.data)
        (self.library / "broken.tbtheme").write_text("{")
        with redirect_stderr(io.StringIO()) as warnings:
            catalog = load_themes(self.builtins, self.library)
        self.assertIn("broken.tbtheme", warnings.getvalue())
        self.assertIn(FIRST, catalog.styles)


@unittest.skipUnless((ROOT / "build/bundle/builtins/adwaita.tbtheme").is_file(), "请先构建主题")
class ThemeIntegrationTest(unittest.TestCase):
    def test_source_import_apply_sync_switch_and_restore(self):
        self.check_import(ROOT / "bin/themebridge", ROOT / "build/bundle")

    def test_staged_import_apply_sync_switch_and_restore(self):
        dest = Path(self.enterContext(tempfile.TemporaryDirectory(dir=ROOT / "build")))
        self.check_import(dest / "usr/bin/themebridge", stage_package(dest))

    def check_import(self, cli, bundle):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        env = dict(os.environ, HOME=str(home), GSETTINGS_BACKEND="keyfile",
                   DBUS_SESSION_BUS_ADDRESS="disabled:", PYTHONPATH="")
        for name in ("CONFIG", "DATA", "CACHE", "STATE"):
            env[f"XDG_{name}_HOME"] = str(home / name.lower())

        def run(*args):
            return subprocess.check_output(args, text=True, env=env, cwd=home, timeout=30).strip()

        def setting(op, name, *value):
            return run("gsettings", op, "org.gnome.desktop.interface", name, *value)

        setting("set", "gtk-theme", "Original")
        setting("set", "accent-color", "pink")
        launcher = home / f"data/applications/{APP_ID}.desktop"
        launcher.parent.mkdir(parents=True)
        launcher.write_text("[Desktop Entry]\nName=自定义入口\nExec=themebridge gui\n")
        original = launcher.read_bytes()
        run(cli, "apply", "--style", "soft")
        integration = home / "data/themebridge"
        links = home / "data/themes"
        marker = integration / ".themebridge-integration.json"

        def check_entry(name, source):
            self.assertEqual(list(links.glob("ThemeBridge-*")), [links / name])
            state = json.loads(marker.read_text())
            self.assertEqual(state["themes"], [name])
            self.assertEqual(Path(state["bundle"]), bundle)
            entries = integration / "gtk"
            if source == integration:
                self.assertFalse(entries.exists())
                self.assertEqual((links / name).readlink(), integration / "themes" / name)
            else:
                self.assertEqual(list(entries.iterdir()), [entries / name])
                self.assertEqual((links / name).readlink(), entries / name)
                for version in ("gtk-3.0", "gtk-4.0"):
                    for sheet in ("gtk.css", "gtk-dark.css"):
                        path = source / "themes" / name / version / sheet
                        self.assertTrue(path.is_file())
                        text = (links / name / version / sheet).read_text()
                        self.assertEqual(text, f'@import url("{path.as_uri()}");\n')

        check_entry("ThemeBridge-soft-pink", bundle)
        self.assertEqual(launcher.read_bytes(), original)
        self.assertNotIn("user-adwaita-", run(cli, "styles"))
        self.assertFalse((home / "config/themebridge/themes").exists())
        before = marker.read_bytes()
        watcher = self.enterContext(subprocess.Popen([cli, "watch"], cwd=home, env=env))
        self.addCleanup(watcher.terminate)
        deadline = time.monotonic() + 10
        while not (home / "cache/themebridge/watch.lock").is_file():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.05)
        run(cli, "import", SAMPLE)
        self.assertIn(SECOND, run(cli, "styles"))
        self.assertEqual(marker.read_bytes(), before)
        check_entry("ThemeBridge-soft-pink", bundle)
        self.assertEqual(setting("get", "gtk-theme"), "'ThemeBridge-soft-pink'")
        saved = home / "config/themebridge/themes/harbor.tbtheme"
        self.assertTrue(saved.is_file())

        def identities():
            return {p.parent.name: (p.stat().st_ino, p.stat().st_mtime_ns)
                    for p in (integration / "themes").glob("*/themebridge.json")}

        setting("set", "color-scheme", "prefer-dark")
        for choice in (FIRST, None, SECOND):
            style = choice or FIRST
            args = ("--style", choice) if choice else ()
            run(cli, "apply", *args)
            current = f"ThemeBridge-{style}-pink-dark"
            self.assertEqual(setting("get", "gtk-theme"), repr(current))
            self.assertEqual(setting("get", "accent-color"), "'pink'")
            check_entry(current, integration)
            folder = links / current
            self.assertEqual({p.name for p in integration.iterdir()}, {marker.name, "themes"})
            generated = integration / "themes"
            expected = {f"ThemeBridge-{style}-{accent}{suffix}"
                        for accent in ACCENTS for suffix in ("", "-dark")}
            self.assertEqual({p.name for p in generated.iterdir()}, expected)
            self.assertEqual(launcher.read_bytes(), original)
            self.assertEqual(json.loads((folder / "themebridge.json").read_text())["style"], style)
            self.assertIn("#10272e", (folder / "gtk-4.0/tokens.css").read_text())
            self.assertIn("#10272e", (folder / "gtk-3.0/gtk.css").read_text())
            if choice == FIRST:
                first_files = identities()
                self.assertEqual(len(first_files), 18)
            elif choice is None:
                self.assertEqual(identities(), first_files)
        setting("set", "color-scheme", "prefer-light")
        deadline = time.monotonic() + 10
        target = f"ThemeBridge-{SECOND}-pink"
        while (setting("get", "gtk-theme") != repr(target)
               or json.loads(marker.read_text())["themes"] != [target]):
            self.assertLess(time.monotonic(), deadline, "导入前启动的监听服务未跟随明暗设置")
            time.sleep(.1)
        check_entry(target, integration)
        run(cli, "apply", "--style", "standard")
        check_entry("ThemeBridge-standard-pink", bundle)
        self.assertEqual({p.name for p in integration.iterdir()}, {marker.name, "gtk"})
        run(cli, "apply", "--style", FIRST)
        check_entry(f"ThemeBridge-{FIRST}-pink", integration)
        self.assertEqual(identities(), first_files)
        run(cli, "restore")
        self.assertEqual(watcher.wait(timeout=10), 0)
        self.assertFalse(integration.exists())
        self.assertEqual(list(launcher.parent.iterdir()), [launcher])
        self.assertEqual(launcher.read_bytes(), original)
        self.assertEqual(setting("get", "gtk-theme"), "'Original'")
        self.assertEqual(setting("get", "accent-color"), "'pink'")
        self.assertEqual(setting("get", "color-scheme"), "'prefer-light'")
        self.assertFalse(list(links.iterdir()))
        self.assertTrue(saved.is_file())
        self.assertIn(FIRST, run(cli, "styles"))
